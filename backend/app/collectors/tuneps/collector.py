import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlmodel import Session, col, or_, select

from app.collectors.base import (
    BaseCollector,
    CollectorBlockedError,
    CollectorUnexpectedPayloadError,
)
from app.collectors.tuneps.client import TunepsClient
from app.collectors.tuneps.normalizer import (
    match_tender_category,
    normalize_tuneps_consultation,
    normalize_tuneps_tender,
    parse_tuneps_datetime,
)
from app.collectors.tuneps.schemas import (
    TunepsConsultationListItem,
    TunepsCriteriaSearch,
    TunepsListItem,
)
from app.core.config import settings
from app.models import (
    AuditLog,
    CollectionRun,
    CollectionRunStatus,
    NoticeType,
    SearchProfile,
    Tender,
    TenderCategory,
    TenderStatus,
    get_datetime_utc,
)
from app.repositories.tender_repository import TenderRepository
from app.schemas.search_profile import normalize_keyword
from app.schemas.tender import CollectedTenderPayload, UpsertAction
from app.services.collection_run_service import CollectionRunService
from app.services.search_profile_service import SearchProfileService
from app.services.tender_service import (
    TUNEPS_SOURCE_NAME,
    TenderDomainError,
    TenderService,
)

logger = logging.getLogger(__name__)
TUNIS_TZ = ZoneInfo("Africa/Tunis")
TRACKED_STATUSES = (TenderStatus.UNDER_REVIEW, TenderStatus.QUALIFIED)


def get_profile_watermark(
    session: Session,
    profile_id: uuid.UUID | None,
    *,
    notice_type: str = NoticeType.TENDER.value,
) -> datetime | None:
    """Return the latest valid publicDt watermark for a given search profile and notice type."""
    target_pid = str(profile_id) if profile_id is not None else None
    runs = session.exec(
        select(CollectionRun)
        .where(CollectionRun.source_name == TUNEPS_SOURCE_NAME)
        .order_by(col(CollectionRun.started_at).desc(), col(CollectionRun.id).desc())
        .limit(100)
    ).all()
    for run in runs:
        details = run.details or {}
        if details.get("profile_id") != target_pid:
            continue
        if details.get("notice_type", NoticeType.TENDER.value) != notice_type:
            continue
        if run.status == CollectionRunStatus.SUCCESS and details.get("watermark_reset"):
            return None
        if run.status not in (
            CollectionRunStatus.SUCCESS,
            CollectionRunStatus.PARTIAL,
        ):
            continue
        if details.get("reached_watermark", True) is False:
            continue
        if details.get("error_count", 0) > 0:
            continue
        raw_wm = details.get("watermark_after")
        if isinstance(raw_wm, str) and raw_wm:
            parsed = datetime.fromisoformat(raw_wm)
            return (
                parsed.replace(tzinfo=UTC)
                if parsed.tzinfo is None
                else parsed.astimezone(UTC)
            )
    return None


def reset_profile_watermark(
    session: Session,
    *,
    profile: SearchProfile | None,
    actor_user_id: uuid.UUID,
    notice_type: str = NoticeType.TENDER.value,
) -> None:
    """Record a watermark reset marker for a search profile without deleting history."""
    profile_id = profile.id if profile is not None else None
    previous = get_profile_watermark(session, profile_id, notice_type=notice_type)
    now = get_datetime_utc()
    marker = CollectionRun(
        source_name=TUNEPS_SOURCE_NAME,
        status=CollectionRunStatus.SUCCESS,
        started_at=now,
        finished_at=now,
        tenders_found=0,
        tenders_created=0,
        tenders_updated=0,
        tenders_skipped=0,
        details={
            "initiated_by": str(actor_user_id),
            "profile_id": str(profile_id) if profile_id is not None else None,
            "profile_name": profile.name if profile is not None else None,
            "notice_type": notice_type,
            "watermark_reset": True,
            "watermark_before": previous.isoformat() if previous else None,
            "watermark_after": None,
            "stop_reason": "watermark_reset",
        },
    )
    session.add(marker)
    session.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action="collector.watermark_reset",
            entity_type="search_profile",
            entity_id=str(profile_id) if profile_id is not None else "default",
            details={
                "profile_name": profile.name if profile is not None else None,
                "previous_watermark": previous.isoformat() if previous else None,
            },
        )
    )
    session.commit()


def _verify_descending_public_dt(
    items: Sequence[TunepsListItem | TunepsConsultationListItem],
) -> None:
    """Verify publicDt is non-increasing on a TUNEPS list page."""
    prev_dt: datetime | None = None
    for item in items:
        if not item.publicDt:
            continue
        try:
            curr_dt = parse_tuneps_datetime(item.publicDt)
        except ValueError:
            continue
        if curr_dt is None:
            continue
        if prev_dt is not None and curr_dt > prev_dt:
            raise CollectorUnexpectedPayloadError(
                "Ordre de tri TUNEPS invalide (publicDt non décroissant)"
            )
        prev_dt = curr_dt


def _build_api_data_search(
    profile: SearchProfile | None,
    *,
    keyword_fr: str | None = None,
    now_utc: datetime,
    pub_date_from_override: datetime | None = None,
    notice_type: str = NoticeType.TENDER.value,
) -> list[TunepsCriteriaSearch]:
    """Build confirmed TUNEPS dataSearch criteria from a SearchProfile."""
    is_consultation = notice_type == NoticeType.CONSULTATION.value
    keyword_key = "shopNmFr" if is_consultation else "bidNmFr"
    deadline_key = "spRecvEndDt" if is_consultation else "bdRecvEndDt"
    criteria = [
        TunepsCriteriaSearch(key="publicYn", value="Y", specificSearch="=")
    ]
    if keyword_fr:
        criteria.append(
            TunepsCriteriaSearch(
                key=keyword_key, value=keyword_fr.upper(), specificSearch="upper_like"
            )
        )

    effective_pub_from = pub_date_from_override
    if profile is not None and profile.pub_date_from is not None:
        if effective_pub_from is None or profile.pub_date_from > effective_pub_from:
            effective_pub_from = profile.pub_date_from

    if effective_pub_from is not None:
        criteria.append(
            TunepsCriteriaSearch(
                key="publicDt",
                value=effective_pub_from.astimezone(TUNIS_TZ).strftime("%Y-%m-%d"),
                specificSearch=">=",
            )
        )
    if profile is None:
        return criteria

    if profile.pub_date_to is not None:
        criteria.append(
            TunepsCriteriaSearch(
                key="publicDt",
                value=profile.pub_date_to.astimezone(TUNIS_TZ).strftime("%Y-%m-%d"),
                specificSearch="<=",
            )
        )
    if profile.open_only:
        criteria.append(
            TunepsCriteriaSearch(
                key=deadline_key,
                value=now_utc.astimezone(TUNIS_TZ).strftime("%Y-%m-%d"),
                specificSearch=">=",
            )
        )
    return criteria


def _matches_profile_app_side(
    payload: CollectedTenderPayload,
    profile: SearchProfile | None,
    *,
    categories_by_id: dict[uuid.UUID, TenderCategory],
    now_utc: datetime,
) -> bool:
    """Apply app-side filters not supported by the TUNEPS API."""
    if profile is None:
        return payload.submission_deadline is None or payload.submission_deadline >= now_utc

    if profile.open_only and (
        payload.submission_deadline is not None
        and payload.submission_deadline < now_utc
    ):
        return False

    if (
        profile.pub_date_from is not None
        and payload.publication_date is not None
        and payload.publication_date < profile.pub_date_from
    ):
        return False

    if (
        profile.pub_date_to is not None
        and payload.publication_date is not None
        and payload.publication_date > profile.pub_date_to
    ):
        return False

    # Keywords across FR / AR / EN
    has_any_keywords = bool(
        profile.keywords_fr or profile.keywords_ar or profile.keywords_en
    )
    if has_any_keywords:
        hay_latin = normalize_keyword(
            f"{payload.title} {payload.description or ''}", is_arabic=False
        )
        hay_ar = normalize_keyword(
            f"{payload.title} {payload.description or ''}", is_arabic=True
        )
        matched_kw = (
            any(kw in hay_latin for kw in profile.keywords_fr)
            or any(kw in hay_latin for kw in profile.keywords_en)
            or any(kw in hay_ar for kw in profile.keywords_ar)
        )
        if not matched_kw:
            return False

    # Category filter
    if profile.category_codes:
        cat = (
            categories_by_id.get(payload.category_id)
            if payload.category_id is not None
            else None
        )
        if cat is None or cat.code not in profile.category_codes:
            return False

    # Buyers include / exclude
    buyer_norm = normalize_keyword(payload.public_buyer, is_arabic=False)
    if profile.buyers_include and not any(
        b in buyer_norm for b in profile.buyers_include
    ):
        return False
    if profile.buyers_exclude and any(
        b in buyer_norm for b in profile.buyers_exclude
    ):
        return False

    # Locations
    if profile.locations:
        loc_norm = normalize_keyword(payload.location or "", is_arabic=False)
        if not any(loc in loc_norm for loc in profile.locations):
            return False

    return True


class TunepsCollector(BaseCollector):
    """Incremental JSON collector for TUNEPS public procurement notices."""

    source_name = TUNEPS_SOURCE_NAME

    def __init__(
        self,
        session: Session,
        *,
        client: TunepsClient | None = None,
        max_tenders_per_run: int | None = None,
        page_size: int | None = None,
        stop_after_unchanged: int | None = None,
        max_requests_per_run: int | None = None,
        refresh_tracked_max: int | None = None,
        watermark_overlap_hours: int | None = None,
    ) -> None:
        self.session = session
        self._injected_client = client
        self.max_tenders_per_run = (
            max_tenders_per_run
            if max_tenders_per_run is not None
            else settings.TUNEPS_MAX_TENDERS_PER_RUN
        )
        self.page_size = (
            page_size if page_size is not None else settings.TUNEPS_PAGE_SIZE
        )
        self.stop_after_unchanged = (
            stop_after_unchanged
            if stop_after_unchanged is not None
            else settings.TUNEPS_STOP_AFTER_UNCHANGED
        )
        self.max_requests_per_run = (
            max_requests_per_run
            if max_requests_per_run is not None
            else settings.TUNEPS_MAX_REQUESTS_PER_RUN
        )
        self.refresh_tracked_max = (
            refresh_tracked_max
            if refresh_tracked_max is not None
            else settings.TUNEPS_REFRESH_TRACKED_MAX
        )
        self.watermark_overlap_hours = (
            watermark_overlap_hours
            if watermark_overlap_hours is not None
            else settings.TUNEPS_WATERMARK_OVERLAP_HOURS
        )
        self.repo = TenderRepository(session)
        self.tender_service = TenderService(session)
        self.run_service = CollectionRunService(session)
        self.profile_service = SearchProfileService(session)

    def _list_tracked_open_tenders(
        self,
        *,
        exclude_refs: set[str],
        now_utc: datetime,
        notice_type: str = NoticeType.TENDER.value,
    ) -> list[Tender]:
        stmt = (
            select(Tender)
            .where(
                col(Tender.source_name) == self.source_name,
                col(Tender.notice_type) == notice_type,
                col(Tender.status).in_(TRACKED_STATUSES),
                col(Tender.source_reference).is_not(None),
                or_(
                    col(Tender.submission_deadline).is_(None),
                    col(Tender.submission_deadline) >= now_utc,
                ),
            )
            .order_by(col(Tender.last_collected_at).asc().nullsfirst())
            .limit(self.refresh_tracked_max + len(exclude_refs))
        )
        rows = list(self.session.exec(stmt).all())
        return [
            t
            for t in rows
            if t.source_reference and t.source_reference not in exclude_refs
        ][: self.refresh_tracked_max]

    def collect(
        self,
        *,
        initiated_by_user_id: str | None = None,
        search_profile_id: uuid.UUID | None = None,
        dry_run: bool = False,
        existing_run_id: uuid.UUID | None = None,
        notice_type: str = NoticeType.TENDER.value,
        max_requests_override: int | None = None,
    ) -> CollectionRun:
        is_consultation = notice_type == NoticeType.CONSULTATION.value
        effective_max_requests = (
            max_requests_override
            if max_requests_override is not None
            else self.max_requests_per_run
        )
        profile: SearchProfile | None = (
            self.profile_service.get_profile(search_profile_id)
            if search_profile_id is not None
            else self.profile_service.get_default_profile()
        )

        run_details: dict[str, Any] = {"notice_type": notice_type}
        if initiated_by_user_id:
            run_details["initiated_by"] = initiated_by_user_id
        if profile is not None:
            run_details["profile_id"] = str(profile.id)
            run_details["profile_name"] = profile.name

        categories = self.repo.list_categories()
        categories_by_id = {c.id: c for c in categories}
        now = get_datetime_utc()

        client = (
            self._injected_client
            if self._injected_client is not None
            else TunepsClient()
        )
        owns_client = self._injected_client is None

        keyword_queries: list[str | None] = (
            list(profile.keywords_fr)
            if profile is not None and profile.keywords_fr
            else [None]
        )

        if dry_run:
            return self._run_dry_preview(
                client=client,
                owns_client=owns_client,
                profile=profile,
                keyword_queries=keyword_queries,
                categories=categories,
                categories_by_id=categories_by_id,
                now=now,
            )

        watermark_before = get_profile_watermark(
            self.session,
            profile.id if profile else None,
            notice_type=notice_type,
        )
        is_initial_run = watermark_before is None
        effective_max_tenders: int | None = (
            self.max_tenders_per_run if is_initial_run else None
        )
        overlap_threshold: datetime | None = (
            watermark_before - timedelta(hours=self.watermark_overlap_hours)
            if watermark_before is not None
            else None
        )

        if existing_run_id is not None:
            existing_run = self.session.get(CollectionRun, existing_run_id)
            if existing_run is None:
                raise ValueError(f"CollectionRun {existing_run_id} introuvable")
            run = existing_run
            run.details = {**run_details, **(run.details or {})}
            self.session.add(run)
            self.session.commit()
        else:
            run = self.run_service.start_run(
                source_name=self.source_name,
                details=run_details,
            )

        found = 0
        created = 0
        updated = 0
        skipped = 0
        filtered_out = 0
        needs_review = 0
        requests_used = 0
        deduplicated_hits = 0
        tracked_refreshed = 0
        reached_watermark = True
        max_public_dt: datetime | None = None
        new_since_last_run: list[str] = []
        deadline_changes: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        stop_reason = "completed"
        final_status: CollectionRunStatus | None = None
        error_message: str | None = None
        seen_ids: set[int] = set()

        try:
            for kw in keyword_queries:
                if (
                    effective_max_tenders is not None
                    and found >= effective_max_tenders
                ):
                    stop_reason = "max_tenders_reached"
                    break
                if requests_used >= effective_max_requests:
                    stop_reason = "max_requests_reached"
                    if not is_initial_run:
                        reached_watermark = False
                    break

                data_search = _build_api_data_search(
                    profile,
                    keyword_fr=kw,
                    now_utc=now,
                    pub_date_from_override=overlap_threshold,
                    notice_type=notice_type,
                )
                page_idx = 0
                unchanged_streak = 0

                while (
                    effective_max_tenders is None or found < effective_max_tenders
                ) and requests_used < effective_max_requests:
                    if is_consultation:
                        cons_list_resp = client.search_consultations(
                            offset=page_idx,
                            limit=self.page_size,
                            data_search=data_search,
                        )
                        items: Sequence[TunepsListItem | TunepsConsultationListItem] = (
                            cons_list_resp.payload.data
                        )
                    else:
                        list_resp = client.search_tenders(
                            offset=page_idx,
                            limit=self.page_size,
                            data_search=data_search,
                        )
                        items = list_resp.payload.data
                    requests_used += 1
                    if not items:
                        break

                    _verify_descending_public_dt(items)

                    kw_stop = False
                    for item in items:
                        try:
                            item_pub_dt = parse_tuneps_datetime(item.publicDt)
                        except ValueError:
                            item_pub_dt = None
                        if item_pub_dt is not None and (
                            max_public_dt is None or item_pub_dt > max_public_dt
                        ):
                            max_public_dt = item_pub_dt

                        if (
                            overlap_threshold is not None
                            and item_pub_dt is not None
                            and item_pub_dt < overlap_threshold
                        ):
                            stop_reason = "watermark_reached"
                            kw_stop = True
                            break

                        if (
                            effective_max_tenders is not None
                            and found >= effective_max_tenders
                        ):
                            stop_reason = "max_tenders_reached"
                            kw_stop = True
                            break
                        if requests_used >= effective_max_requests:
                            stop_reason = "max_requests_reached"
                            if not is_initial_run:
                                reached_watermark = False
                            kw_stop = True
                            break

                        item_id = (
                            item.spShopMasterId
                            if isinstance(item, TunepsConsultationListItem)
                            else item.epBidMasterId
                        )
                        if item_id in seen_ids:
                            deduplicated_hits += 1
                            continue
                        seen_ids.add(item_id)

                        if profile is None or profile.open_only:
                            raw_dl = (
                                item.spRecvEndDt
                                if isinstance(item, TunepsConsultationListItem)
                                else item.bdRecvEndDt
                            )
                            try:
                                dl = parse_tuneps_datetime(raw_dl)
                            except ValueError:
                                dl = None
                            if dl is not None and dl < now:
                                filtered_out += 1
                                continue

                        try:
                            if isinstance(item, TunepsConsultationListItem):
                                cons_detail_resp = client.get_consultation_detail(
                                    item.spShopMasterId
                                )
                                requests_used += 1
                                payload = normalize_tuneps_consultation(
                                    cons_detail_resp.payload,
                                    categories=categories,
                                )
                            else:
                                detail_resp = client.get_tender_detail(
                                    item.epBidMasterId
                                )
                                requests_used += 1
                                payload = normalize_tuneps_tender(
                                    detail_resp.payload,
                                    categories=categories,
                                )
                            if not _matches_profile_app_side(
                                payload,
                                profile,
                                categories_by_id=categories_by_id,
                                now_utc=now,
                            ):
                                filtered_out += 1
                                continue

                            found += 1
                            res = self.tender_service.upsert_collected_tender(
                                payload,
                                collection_run_id=run.id,
                                source_name=self.source_name,
                            )
                            if res.action == UpsertAction.CREATED:
                                created += 1
                                new_since_last_run.append(payload.reference_number)
                                unchanged_streak = 0
                            elif res.action == UpsertAction.UPDATED:
                                updated += 1
                                unchanged_streak = 0
                            elif res.action == UpsertAction.SKIPPED:
                                skipped += 1
                                unchanged_streak += 1
                            else:
                                needs_review += 1
                                unchanged_streak = 0
                        except (
                            CollectorBlockedError,
                            CollectorUnexpectedPayloadError,
                        ):
                            raise
                        except (ValueError, TenderDomainError) as exc:
                            self.session.rollback()
                            failed_item_id: int | None = (
                                item.epBidMasterId
                                if isinstance(item, TunepsListItem)
                                else item.spShopMasterId
                                if isinstance(item, TunepsConsultationListItem)
                                else None
                            )
                            errors.append(
                                {
                                    "ep_bid_master_id": failed_item_id,
                                    "error": str(exc),
                                }
                            )
                            unchanged_streak = 0

                        if unchanged_streak >= self.stop_after_unchanged:
                            stop_reason = "unchanged_streak_reached"
                            kw_stop = True
                            break

                    if kw_stop or len(items) < self.page_size:
                        break
                    if requests_used >= self.max_requests_per_run and not is_initial_run:
                        stop_reason = "max_requests_reached"
                        reached_watermark = False
                        break
                    page_idx += 1

            # Point 8 & 11: Always refresh tracked tenders within remaining request budget
            tracked_candidates = self._list_tracked_open_tenders(
                exclude_refs={str(eid) for eid in seen_ids},
                now_utc=now,
                notice_type=notice_type,
            )
            for tracked in tracked_candidates:
                if requests_used >= effective_max_requests:
                    break
                if not tracked.source_reference or not tracked.source_reference.isdigit():
                    continue
                master_id = int(tracked.source_reference)
                try:
                    if is_consultation:
                        cons_detail_resp = client.get_consultation_detail(master_id)
                        requests_used += 1
                        payload = normalize_tuneps_consultation(
                            cons_detail_resp.payload,
                            categories=categories,
                        )
                    else:
                        detail_resp = client.get_tender_detail(master_id)
                        requests_used += 1
                        payload = normalize_tuneps_tender(
                            detail_resp.payload,
                            categories=categories,
                        )
                    res = self.tender_service.upsert_collected_tender(
                        payload,
                        collection_run_id=run.id,
                        source_name=self.source_name,
                    )
                    tracked_refreshed += 1
                    if res.action == UpsertAction.UPDATED:
                        updated += 1
                        if "submission_deadline" in res.changed_fields:
                            deadline_changes.append(
                                {
                                    "tender_id": str(tracked.id),
                                    "reference_number": tracked.reference_number,
                                    "title": payload.title,
                                    "new_deadline": (
                                        payload.submission_deadline.isoformat()
                                        if payload.submission_deadline
                                        else None
                                    ),
                                }
                            )
                    elif res.action == UpsertAction.SKIPPED:
                        skipped += 1
                except (CollectorBlockedError, CollectorUnexpectedPayloadError):
                    raise
                except (ValueError, TenderDomainError) as exc:
                    self.session.rollback()
                    errors.append(
                        {"ep_bid_master_id": master_id, "error": str(exc)}
                    )

        except CollectorBlockedError as exc:
            self.session.rollback()
            final_status = CollectionRunStatus.BLOCKED
            error_message = str(exc)
            stop_reason = "blocked"
        except CollectorUnexpectedPayloadError as exc:
            self.session.rollback()
            final_status = CollectionRunStatus.FAILED
            error_message = str(exc)
            stop_reason = "invalid_payload"
        except Exception as exc:
            self.session.rollback()
            final_status = CollectionRunStatus.FAILED
            error_message = f"Erreur interne du collecteur: {type(exc).__name__}"
            stop_reason = "unexpected_error"
            logger.exception("TunepsCollector unexpected failure")
        finally:
            if owns_client:
                client.close()

            if final_status is None:
                if not reached_watermark:
                    final_status = CollectionRunStatus.PARTIAL
                    error_message = (
                        "Collecte incomplète (plafond de requêtes atteint avant le point de repère), relancez."
                    )
                elif errors:
                    final_status = CollectionRunStatus.PARTIAL
                else:
                    final_status = CollectionRunStatus.SUCCESS

            if (
                final_status in (CollectionRunStatus.FAILED, CollectionRunStatus.BLOCKED)
                or not reached_watermark
                or errors
            ):
                watermark_after = watermark_before
            elif max_public_dt is not None:
                watermark_after = (
                    max(watermark_before, max_public_dt)
                    if watermark_before is not None
                    else max_public_dt
                )
            else:
                watermark_after = watermark_before

            run.status = final_status
            run.finished_at = get_datetime_utc()
            run.tenders_found = found
            run.tenders_created = created
            run.tenders_updated = updated
            run.tenders_skipped = skipped
            run.error_message = error_message
            run.details = {
                **run_details,
                "stop_reason": stop_reason,
                "is_initial_run": is_initial_run,
                "reached_watermark": reached_watermark,
                "watermark_before": (
                    watermark_before.isoformat() if watermark_before else None
                ),
                "watermark_after": (
                    watermark_after.isoformat() if watermark_after else None
                ),
                "new_since_last_run": new_since_last_run,
                "requests_used": requests_used,
                "max_requests_per_run": self.max_requests_per_run,
                "filtered_out": filtered_out,
                "keywords_queries": len(keyword_queries),
                "deduplicated_hits": deduplicated_hits,
                "tracked_refreshed": tracked_refreshed,
                "deadline_changes": deadline_changes,
                "needs_review_count": needs_review,
                "error_count": len(errors),
                "errors": errors[:20],
            }
            self.session.add(run)
            self.session.commit()
            self.session.refresh(run)

        return run

    def _run_dry_preview(
        self,
        *,
        client: TunepsClient,
        owns_client: bool,
        profile: SearchProfile | None,
        keyword_queries: list[str | None],
        categories: list[TenderCategory],
        categories_by_id: dict[uuid.UUID, TenderCategory],
        now: datetime,
    ) -> CollectionRun:
        """Preview matching tenders on 1 page per keyword without writing to DB."""
        matching = 0
        filtered_out = 0
        requests_used = 0
        seen_ids: set[int] = set()
        error_message: str | None = None
        status_val = CollectionRunStatus.SUCCESS

        try:
            for kw in keyword_queries:
                if requests_used >= self.max_requests_per_run:
                    break
                data_search = _build_api_data_search(
                    profile, keyword_fr=kw, now_utc=now
                )
                resp = client.search_tenders(
                    offset=0, limit=self.page_size, data_search=data_search
                )
                requests_used += 1
                _verify_descending_public_dt(resp.payload.data)
                for item in resp.payload.data:
                    if item.epBidMasterId in seen_ids:
                        continue
                    seen_ids.add(item.epBidMasterId)

                    title = (
                        item.bidNmFr or item.bidNmAr or item.bidNmEn or ""
                    ).strip()
                    buyer = (item.bidInstNm or "").strip()
                    if not title or not buyer:
                        filtered_out += 1
                        continue
                    try:
                        dl = parse_tuneps_datetime(item.bdRecvEndDt)
                    except ValueError:
                        dl = None
                    try:
                        pub = parse_tuneps_datetime(item.publicDt)
                    except ValueError:
                        pub = None
                    if pub and dl and dl < pub:
                        filtered_out += 1
                        continue

                    cat_id = match_tender_category(
                        categories=categories, title=title, sector_labels=[]
                    )
                    preview_payload = CollectedTenderPayload(
                        title=title if len(title) >= 3 else f"{title} ---",
                        reference_number=item.bidNo,
                        public_buyer=buyer if len(buyer) >= 2 else f"{buyer} -",
                        category_id=cat_id,
                        publication_date=pub,
                        submission_deadline=dl,
                        location=item.executionPlaceStrFr,
                        source_reference=str(item.epBidMasterId),
                        source_name=self.source_name,
                    )
                    if _matches_profile_app_side(
                        preview_payload,
                        profile,
                        categories_by_id=categories_by_id,
                        now_utc=now,
                    ):
                        matching += 1
                    else:
                        filtered_out += 1
        except CollectorBlockedError as exc:
            status_val = CollectionRunStatus.BLOCKED
            error_message = str(exc)
        except CollectorUnexpectedPayloadError as exc:
            status_val = CollectionRunStatus.FAILED
            error_message = str(exc)
        finally:
            if owns_client:
                client.close()

        return CollectionRun(
            id=uuid.UUID(int=0),
            source_name=self.source_name,
            status=status_val,
            started_at=now,
            finished_at=get_datetime_utc(),
            tenders_found=matching,
            tenders_created=0,
            tenders_updated=0,
            tenders_skipped=0,
            error_message=error_message,
            details={
                "dry_run": True,
                "matching_count": matching,
                "filtered_out": filtered_out,
                "requests_used": requests_used,
                "profile_id": str(profile.id) if profile else None,
                "profile_name": profile.name if profile else None,
            },
        )

    def collect_all(
        self,
        *,
        initiated_by_user_id: str | None = None,
        search_profile_id: uuid.UUID | None = None,
        tender_run_id: uuid.UUID | None = None,
    ) -> tuple[CollectionRun, CollectionRun | None]:
        """Run tenders then consultations sequentially sharing max_requests_per_run."""
        tender_budget = max(1, self.max_requests_per_run // 2)
        consultation_budget = max(1, self.max_requests_per_run - tender_budget)

        tender_run = self.collect(
            initiated_by_user_id=initiated_by_user_id,
            search_profile_id=search_profile_id,
            existing_run_id=tender_run_id,
            notice_type=NoticeType.TENDER.value,
            max_requests_override=tender_budget,
        )
        if tender_run.status == CollectionRunStatus.BLOCKED:
            return tender_run, None

        consultation_run = self.collect(
            initiated_by_user_id=initiated_by_user_id,
            search_profile_id=search_profile_id,
            notice_type=NoticeType.CONSULTATION.value,
            max_requests_override=consultation_budget,
        )
        return tender_run, consultation_run
