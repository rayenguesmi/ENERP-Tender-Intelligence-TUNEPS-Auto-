import math
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import exists
from sqlmodel import Session, col, func, or_, select

from app.api.deps import CurrentUser, SessionDep, require_roles
from app.collectors.tuneps.collector import (
    get_profile_watermark,
    reset_profile_watermark,
)
from app.core.config import settings
from app.models import (
    CollectionRun,
    CollectionRunStatus,
    Message,
    NoticeType,
    RoleName,
    Tender,
    TenderCategory,
    TenderCategoryLink,
    TenderUpdate,
    get_datetime_utc,
)
from app.schemas import (
    CollectionRunPublic,
    CollectorLivePublic,
    CollectorProgressPublic,
    CollectorStatusPublic,
    OpenTenderCategorySummary,
    OpenTenderItem,
    OpenTendersPublic,
    TenderCategoryPublic,
)
from app.services.collection_run_service import CollectionRunService
from app.services.search_profile_service import SearchProfileService

router = APIRouter(prefix="/collector", tags=["collector"])


def _compute_days_left(deadline: datetime | None, now_utc: datetime) -> int | None:
    if deadline is None:
        return None
    dl_utc = (
        deadline.replace(tzinfo=UTC)
        if deadline.tzinfo is None
        else deadline.astimezone(UTC)
    )
    return math.ceil((dl_utc - now_utc).total_seconds() / 86400)


def _build_open_tender_items(
    session: Session,
    tenders: list[Tender],
    *,
    now_utc: datetime,
    last_success_at: datetime | None,
    running_run_id: uuid.UUID | None,
) -> list[OpenTenderItem]:
    if not tenders:
        return []
    tender_ids = [t.id for t in tenders]
    link_rows = session.exec(
        select(TenderCategoryLink.tender_id, TenderCategory)
        .join(
            TenderCategory,
            col(TenderCategory.id) == col(TenderCategoryLink.category_id),
        )
        .where(col(TenderCategoryLink.tender_id).in_(tender_ids))
        .order_by(col(TenderCategory.code).asc())
    ).all()

    cats_by_tender: dict[uuid.UUID, list[TenderCategoryPublic]] = {
        tid: [] for tid in tender_ids
    }
    for tid, cat in link_rows:
        cats_by_tender[tid].append(TenderCategoryPublic.model_validate(cat))

    modified_ids: set[uuid.UUID] = set()
    created_in_running_ids: set[uuid.UUID] = set()
    if running_run_id is not None:
        run_updates = session.exec(
            select(TenderUpdate.tender_id, TenderUpdate.change_type).where(
                col(TenderUpdate.collection_run_id) == running_run_id,
                col(TenderUpdate.tender_id).in_(tender_ids),
            )
        ).all()
        for tid, ctype in run_updates:
            if ctype == "collected_created":
                created_in_running_ids.add(tid)
            else:
                modified_ids.add(tid)

    items: list[OpenTenderItem] = []
    for t in tenders:
        created_utc = (
            t.created_at.replace(tzinfo=UTC)
            if t.created_at.tzinfo is None
            else t.created_at.astimezone(UTC)
        )
        is_new = (t.id in created_in_running_ids) or (
            last_success_at is not None and created_utc >= last_success_at
        )
        items.append(
            OpenTenderItem(
                id=t.id,
                reference_number=t.reference_number,
                title=t.title,
                public_buyer=t.public_buyer,
                publication_date=t.publication_date,
                submission_deadline=t.submission_deadline,
                days_left=_compute_days_left(t.submission_deadline, now_utc),
                location=t.location,
                source_url=t.source_url,
                notice_type=t.notice_type,
                status=t.status,
                categories=cats_by_tender.get(t.id, []),
                is_new=is_new,
                is_modified=t.id in modified_ids,
                last_collected_at=t.last_collected_at,
            )
        )
    return items


@router.get("/status", response_model=CollectorStatusPublic)
def get_collector_status(
    session: SessionDep,
    _current_user: CurrentUser,
    search_profile_id: uuid.UUID | None = Query(default=None),
) -> CollectorStatusPublic:
    """Return TUNEPS collector status, latest run, last success, watermark, and progress."""
    CollectionRunService(session).expire_stale_runs("tuneps")

    profile_service = SearchProfileService(session)
    profile = (
        profile_service.get_profile(search_profile_id)
        if search_profile_id is not None
        else profile_service.get_default_profile()
    )
    watermark = get_profile_watermark(session, profile.id if profile else None)

    recent_runs = list(
        session.exec(
            select(CollectionRun)
            .where(CollectionRun.source_name == "tuneps")
            .order_by(
                col(CollectionRun.started_at).desc(), col(CollectionRun.id).desc()
            )
            .limit(20)
        ).all()
    )
    latest_run = recent_runs[0] if recent_runs else None
    running_run = next(
        (r for r in recent_runs if r.status == CollectionRunStatus.RUNNING), None
    )
    is_running = running_run is not None
    is_blocked = (
        latest_run is not None and latest_run.status == CollectionRunStatus.BLOCKED
    )

    last_success_run = session.exec(
        select(CollectionRun)
        .where(
            CollectionRun.source_name == "tuneps",
            col(CollectionRun.status).in_(
                [CollectionRunStatus.SUCCESS, CollectionRunStatus.PARTIAL]
            ),
        )
        .order_by(col(CollectionRun.finished_at).desc())
        .limit(1)
    ).first()

    progress: CollectorProgressPublic | None = None
    if running_run is not None:
        d = running_run.details or {}
        progress = CollectorProgressPublic(
            phase=str(d.get("phase") or "collecting"),
            pages_read=int(d.get("pages_read") or 0),
            requests_used=int(d.get("requests_used") or 0),
            max_requests=int(
                d.get("max_requests_per_run") or settings.TUNEPS_MAX_REQUESTS_PER_RUN
            ),
            tenders_found=running_run.tenders_found,
            tenders_created=running_run.tenders_created,
            tenders_updated=running_run.tenders_updated,
            filtered_out=int(d.get("filtered_out") or 0),
        )

    return CollectorStatusPublic(
        enabled=settings.TUNEPS_COLLECTOR_ENABLED,
        is_running=is_running,
        is_blocked=is_blocked,
        latest_run=(
            CollectionRunPublic.model_validate(latest_run) if latest_run else None
        ),
        last_success_at=(
            last_success_run.finished_at or last_success_run.started_at
            if last_success_run
            else None
        ),
        watermark=watermark,
        progress=progress,
        recent_runs=[CollectionRunPublic.model_validate(r) for r in recent_runs],
    )


@router.get("/open-tenders", response_model=OpenTendersPublic)
def list_open_tuneps_tenders(
    session: SessionDep,
    _current_user: CurrentUser,
    category: str | None = Query(default=None, max_length=64),
    search: str | None = Query(default=None, max_length=200),
    only_new: bool = Query(default=False),
    profile_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> OpenTendersPublic:
    """List non-expired TUNEPS tenders grouped by ENERP category."""
    return _list_open_by_notice_type(
        session=session,
        notice_type=NoticeType.TENDER.value,
        category=category,
        search=search,
        only_new=only_new,
        profile_id=profile_id,
        page=page,
        page_size=page_size,
    )


@router.get("/consultations/open", response_model=OpenTendersPublic)
def list_open_tuneps_consultations(
    session: SessionDep,
    _current_user: CurrentUser,
    category: str | None = Query(default=None, max_length=64),
    search: str | None = Query(default=None, max_length=200),
    only_new: bool = Query(default=False),
    profile_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> OpenTendersPublic:
    """List non-expired TUNEPS consultations grouped by ENERP category."""
    return _list_open_by_notice_type(
        session=session,
        notice_type=NoticeType.CONSULTATION.value,
        category=category,
        search=search,
        only_new=only_new,
        profile_id=profile_id,
        page=page,
        page_size=page_size,
    )


def _list_open_by_notice_type(
    *,
    session: SessionDep,
    notice_type: str,
    category: str | None,
    search: str | None,
    only_new: bool,
    profile_id: uuid.UUID | None,
    page: int,
    page_size: int,
) -> OpenTendersPublic:
    now_utc = get_datetime_utc()

    last_success_run = session.exec(
        select(CollectionRun)
        .where(
            CollectionRun.source_name == "tuneps",
            col(CollectionRun.status).in_(
                [CollectionRunStatus.SUCCESS, CollectionRunStatus.PARTIAL]
            ),
        )
        .order_by(col(CollectionRun.finished_at).desc())
        .limit(1)
    ).first()
    last_success_at = (
        last_success_run.finished_at or last_success_run.started_at
        if last_success_run
        else None
    )
    if last_success_at is not None and last_success_at.tzinfo is None:
        last_success_at = last_success_at.replace(tzinfo=UTC)

    running_run = session.exec(
        select(CollectionRun)
        .where(
            CollectionRun.source_name == "tuneps",
            CollectionRun.status == CollectionRunStatus.RUNNING,
        )
        .limit(1)
    ).first()

    base_filters = [
        col(Tender.source_name) == "tuneps",
        col(Tender.notice_type) == notice_type,
        col(Tender.is_demo).is_(False),
        col(Tender.submission_deadline).is_not(None),
        col(Tender.submission_deadline) >= now_utc,
    ]
    if profile_id is not None:
        # Optional profile context reserved for future per-profile filtering
        _ = profile_id

    total_open = session.exec(
        select(func.count(col(Tender.id))).where(*base_filters)
    ).one()

    active_cats = list(
        session.exec(
            select(TenderCategory)
            .where(
                col(TenderCategory.is_active).is_(True),
                col(TenderCategory.code) != "other",
            )
            .order_by(col(TenderCategory.code).asc())
        ).all()
    )

    cat_count_rows = session.exec(
        select(
            col(TenderCategoryLink.category_id),
            func.count(func.distinct(col(TenderCategoryLink.tender_id))),
        )
        .join(Tender, col(Tender.id) == col(TenderCategoryLink.tender_id))
        .where(*base_filters)
        .group_by(col(TenderCategoryLink.category_id))
    ).all()
    cat_counts_map = dict(cat_count_rows)

    uncategorized_count = session.exec(
        select(func.count(col(Tender.id))).where(
            *base_filters,
            ~exists().where(col(TenderCategoryLink.tender_id) == col(Tender.id)),
        )
    ).one()

    query_filters = list(base_filters)
    if search and search.strip():
        term = f"%{search.strip()}%"
        query_filters.append(
            or_(
                col(Tender.title).ilike(term),
                col(Tender.reference_number).ilike(term),
                col(Tender.public_buyer).ilike(term),
            )
        )
    if only_new and last_success_at is not None:
        query_filters.append(col(Tender.created_at) >= last_success_at)
    if category == "uncategorized":
        query_filters.append(
            ~exists().where(col(TenderCategoryLink.tender_id) == col(Tender.id))
        )
    elif category and category != "all":
        cat_obj = next((c for c in active_cats if c.code == category), None)
        if cat_obj is None:
            return OpenTendersPublic(
                data=[],
                count=0,
                page=page,
                page_size=page_size,
                total_open=total_open,
                uncategorized_count=uncategorized_count,
                categories=[
                    OpenTenderCategorySummary(
                        id=c.id,
                        code=c.code,
                        name_fr=c.name_fr,
                        name_en=c.name_en,
                        name_ar=c.name_ar,
                        count=cat_counts_map.get(c.id, 0),
                    )
                    for c in active_cats
                ],
            )
        query_filters.append(
            exists().where(
                col(TenderCategoryLink.tender_id) == col(Tender.id),
                col(TenderCategoryLink.category_id) == cat_obj.id,
            )
        )

    filtered_count = session.exec(
        select(func.count(col(Tender.id))).where(*query_filters)
    ).one()

    skip = (page - 1) * page_size
    tenders = list(
        session.exec(
            select(Tender)
            .where(*query_filters)
            .order_by(col(Tender.submission_deadline).asc(), col(Tender.id).asc())
            .offset(skip)
            .limit(page_size)
        ).all()
    )

    items = _build_open_tender_items(
        session,
        tenders,
        now_utc=now_utc,
        last_success_at=last_success_at,
        running_run_id=running_run.id if running_run else None,
    )

    return OpenTendersPublic(
        data=items,
        count=filtered_count,
        page=page,
        page_size=page_size,
        total_open=total_open,
        uncategorized_count=uncategorized_count,
        categories=[
            OpenTenderCategorySummary(
                id=c.id,
                code=c.code,
                name_fr=c.name_fr,
                name_en=c.name_en,
                name_ar=c.name_ar,
                count=cat_counts_map.get(c.id, 0),
            )
            for c in active_cats
        ],
    )


@router.get("/live", response_model=CollectorLivePublic)
def get_collector_live_updates(
    session: SessionDep,
    _current_user: CurrentUser,
    since: str = Query(..., description="ISO timestamp or CollectionRun UUID"),
) -> CollectorLivePublic:
    """Return non-expired TUNEPS tenders created or updated since a timestamp or run_id."""
    return _get_live_by_notice_type(
        session=session, since=since, notice_type=NoticeType.TENDER.value
    )


@router.get("/consultations/live", response_model=CollectorLivePublic)
def get_collector_consultations_live_updates(
    session: SessionDep,
    _current_user: CurrentUser,
    since: str = Query(..., description="ISO timestamp or CollectionRun UUID"),
) -> CollectorLivePublic:
    """Return non-expired TUNEPS consultations created or updated since a timestamp or run_id."""
    return _get_live_by_notice_type(
        session=session, since=since, notice_type=NoticeType.CONSULTATION.value
    )


def _get_live_by_notice_type(
    *,
    session: SessionDep,
    since: str,
    notice_type: str,
) -> CollectorLivePublic:
    now_utc = get_datetime_utc()
    running_run_id: uuid.UUID | None = None
    since_dt: datetime | None = None

    try:
        run_uuid = uuid.UUID(since)
        run = session.get(CollectionRun, run_uuid)
        if not run:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Exécution de collecte introuvable",
            )
        running_run_id = run.id
        since_dt = (
            run.started_at.replace(tzinfo=UTC)
            if run.started_at.tzinfo is None
            else run.started_at.astimezone(UTC)
        )
    except ValueError:
        try:
            parsed = datetime.fromisoformat(since)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Paramètre 'since' invalide (ISO timestamp ou UUID attendu)",
            ) from exc
        since_dt = (
            parsed.replace(tzinfo=UTC)
            if parsed.tzinfo is None
            else parsed.astimezone(UTC)
        )

    stmt = (
        select(Tender)
        .where(
            col(Tender.source_name) == "tuneps",
            col(Tender.notice_type) == notice_type,
            col(Tender.is_demo).is_(False),
            col(Tender.submission_deadline).is_not(None),
            col(Tender.submission_deadline) >= now_utc,
            col(Tender.updated_at) >= since_dt,
        )
        .order_by(col(Tender.submission_deadline).asc(), col(Tender.id).asc())
        .limit(100)
    )
    tenders = list(session.exec(stmt).all())
    items = _build_open_tender_items(
        session,
        tenders,
        now_utc=now_utc,
        last_success_at=since_dt,
        running_run_id=running_run_id,
    )
    return CollectorLivePublic(items=items, server_time=now_utc)


@router.post("/watermark/reset", response_model=Message)
def reset_collector_watermark(
    session: SessionDep,
    current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR)),
    ],
    search_profile_id: uuid.UUID | None = Query(default=None),
    notice_type: str = Query(default=NoticeType.TENDER.value),
) -> Message:
    """Reset the incremental publicDt watermark for a search profile (Admin only)."""
    profile_service = SearchProfileService(session)
    profile = (
        profile_service.get_profile(search_profile_id)
        if search_profile_id is not None
        else profile_service.get_default_profile()
    )
    reset_profile_watermark(
        session,
        profile=profile,
        actor_user_id=current_user.id,
        notice_type=notice_type,
    )
    return Message(message="Point de repère réinitialisé")
