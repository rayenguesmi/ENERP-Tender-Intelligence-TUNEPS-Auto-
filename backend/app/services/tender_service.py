import hashlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException, status
from sqlmodel import Session

from app.models import (
    AuditLog,
    CollectionRun,
    Tender,
    TenderCategory,
    TenderStatus,
    TenderUpdate,
    User,
    get_datetime_utc,
)
from app.repositories.tender_repository import TenderRepository
from app.schemas.collection_run import (
    CollectionRunTenderItem,
    CollectionRunTendersPublic,
)
from app.schemas.tender import (
    CollectedTenderPayload,
    SortOrder,
    TenderCategoryPublic,
    TenderCreate,
    TenderDetailPublic,
    TenderDocumentPublic,
    TenderPublic,
    TenderSortField,
    TendersPublic,
    TenderTechnicalUpdate,
    TenderUpdatePublic,
    TenderUpdateRequest,
    UpsertAction,
    UpsertCollectedTenderResult,
)
from app.services.classification_service import ClassificationService

TUNEPS_SOURCE_NAME = "tuneps"
MANUAL_IMPORT_SOURCE_NAME = "manual_import"
ALLOWED_COLLECTED_SOURCE_NAMES = frozenset(
    {TUNEPS_SOURCE_NAME, MANUAL_IMPORT_SOURCE_NAME}
)
AMENDMENT_TRIGGER_FIELDS = frozenset({"submission_deadline", "title", "description"})
HUMAN_PROTECTED_STATUSES = frozenset(
    {TenderStatus.UNDER_REVIEW, TenderStatus.QUALIFIED}
)
TERMINAL_STATUSES = frozenset(
    {TenderStatus.CLOSED, TenderStatus.CANCELLED, TenderStatus.EXPIRED}
)


class TenderDomainError(ValueError):
    """Domain-level validation error raised outside HTTP route handlers."""


COLLECTOR_UPDATABLE_FIELDS: tuple[tuple[str, str], ...] = (
    ("title", "Titre"),
    ("reference_number", "Numéro de référence"),
    ("public_buyer", "Acheteur public"),
    ("description", "Description"),
    ("category_id", "Catégorie"),
    ("publication_date", "Date de publication"),
    ("submission_deadline", "Date limite de soumission"),
    ("location", "Localisation"),
    ("estimated_budget", "Budget estimé"),
    ("currency", "Devise"),
    ("source_url", "URL source"),
    ("source_reference", "Référence source"),
)

TRACKED_FIELDS: tuple[tuple[str, str], ...] = (
    ("title", "Titre"),
    ("reference_number", "Numéro de référence"),
    ("public_buyer", "Acheteur public"),
    ("description", "Description"),
    ("category_id", "Catégorie"),
    ("publication_date", "Date de publication"),
    ("submission_deadline", "Date limite de soumission"),
    ("location", "Localisation"),
    ("estimated_budget", "Budget estimé"),
    ("currency", "Devise"),
    ("source_url", "URL source"),
    ("source_reference", "Référence source"),
    ("status", "Statut"),
    ("technical_notes", "Notes techniques"),
)


def compute_dedup_fingerprint(
    source_name: str, reference_number: str, public_buyer: str, title: str
) -> str:
    normalized = "|".join(
        part.strip().lower()
        for part in (source_name, reference_number, public_buyer, title)
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _serialize_field_value(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return dt.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return str(value)


class TenderService:
    """Business logic for tender management, immutable history, and audit logging."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = TenderRepository(session)

    def list_categories(self) -> list[TenderCategory]:
        return self.repo.list_categories()

    def list_tenders(
        self,
        *,
        search: str | None = None,
        category_id: uuid.UUID | None = None,
        status_filter: TenderStatus | None = None,
        source_name: str | None = None,
        notice_type: str | None = None,
        pub_date_from: datetime | None = None,
        pub_date_to: datetime | None = None,
        deadline_from: datetime | None = None,
        deadline_to: datetime | None = None,
        is_demo: bool | None = None,
        sort_by: TenderSortField = TenderSortField.CREATED_AT,
        sort_order: SortOrder = SortOrder.DESC,
        page: int = 1,
        page_size: int = 20,
    ) -> TendersPublic:
        skip = (page - 1) * page_size
        tenders, count, doc_counts = self.repo.list_tenders(
            search=search,
            category_id=category_id,
            status=status_filter,
            source_name=source_name,
            notice_type=notice_type,
            pub_date_from=pub_date_from,
            pub_date_to=pub_date_to,
            deadline_from=deadline_from,
            deadline_to=deadline_to,
            is_demo=is_demo,
            sort_by=sort_by,
            sort_order=sort_order,
            skip=skip,
            limit=page_size,
        )
        items = [self._to_public(t, doc_counts.get(t.id, 0)) for t in tenders]
        return TendersPublic(data=items, count=count, page=page, page_size=page_size)

    def list_tenders_for_run(
        self,
        run_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> CollectionRunTendersPublic:
        run = self.session.get(CollectionRun, run_id)
        if not run:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Exécution de collecte introuvable",
            )
        skip = (page - 1) * page_size
        rows, count, doc_counts = self.repo.list_tenders_for_run(
            run_id, skip=skip, limit=page_size
        )
        items = [
            CollectionRunTenderItem(
                **self._to_public(tender, doc_counts.get(tender.id, 0)).model_dump(),
                change_type="created" if is_created else "updated",
            )
            for tender, is_created in rows
        ]
        return CollectionRunTendersPublic(
            data=items, count=count, page=page, page_size=page_size
        )

    def get_tender_detail(self, tender_id: uuid.UUID) -> TenderDetailPublic:
        tender = self.repo.get_detail_by_id(tender_id)
        if not tender:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Appel d'offres introuvable",
            )
        sorted_docs = sorted(
            tender.documents, key=lambda d: d.created_at, reverse=True
        )
        sorted_history = sorted(
            tender.updates, key=lambda u: u.detected_at, reverse=True
        )
        base = self._to_public(tender, len(sorted_docs))
        return TenderDetailPublic(
            **base.model_dump(),
            documents=[TenderDocumentPublic.model_validate(d) for d in sorted_docs],
            history=[TenderUpdatePublic.model_validate(u) for u in sorted_history],
        )

    def create_tender(
        self, payload: TenderCreate, actor: User
    ) -> TenderDetailPublic:
        if payload.category_id is not None:
            category = self.repo.get_category_by_id(payload.category_id)
            if not category:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Catégorie introuvable",
                )

        if payload.source_reference:
            existing = self.repo.get_by_source_ref(
                payload.source_name, payload.source_reference
            )
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Un appel d'offres avec cette référence source existe déjà",
                )

        now = get_datetime_utc()
        fingerprint = compute_dedup_fingerprint(
            payload.source_name,
            payload.reference_number,
            payload.public_buyer,
            payload.title,
        )
        tender = Tender(
            title=payload.title.strip(),
            reference_number=payload.reference_number.strip(),
            public_buyer=payload.public_buyer.strip(),
            description=payload.description,
            category_id=payload.category_id,
            publication_date=payload.publication_date,
            submission_deadline=payload.submission_deadline,
            location=payload.location,
            estimated_budget=payload.estimated_budget,
            currency=payload.currency,
            source_name=payload.source_name,
            source_url=payload.source_url,
            source_reference=payload.source_reference,
            dedup_fingerprint=fingerprint,
            status=payload.status,
            technical_notes=payload.technical_notes,
            is_demo=payload.is_demo,
            created_at=now,
            updated_at=now,
        )
        self.repo.save_tender(tender)

        self.repo.add_history(
            [
                TenderUpdate(
                    tender_id=tender.id,
                    changed_by_user_id=actor.id,
                    changed_by_email=actor.email,
                    change_type="created",
                    field_name=None,
                    old_value=None,
                    new_value=tender.reference_number,
                    summary=f"Création de l'appel d'offres ({tender.reference_number})",
                    detected_at=now,
                )
            ]
        )
        self.session.add(
            AuditLog(
                actor_user_id=actor.id,
                action="tender.created",
                entity_type="tender",
                entity_id=str(tender.id),
                details={
                    "reference_number": tender.reference_number,
                    "is_demo": tender.is_demo,
                },
            )
        )
        self.session.commit()
        return self.get_tender_detail(tender.id)

    def update_tender(
        self, tender_id: uuid.UUID, payload: TenderUpdateRequest, actor: User
    ) -> TenderDetailPublic:
        tender = self.repo.get_by_id(tender_id)
        if not tender:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Appel d'offres introuvable",
            )

        update_data = payload.model_dump(exclude_unset=True)
        if "category_id" in update_data and update_data["category_id"] is not None:
            if not self.repo.get_category_by_id(update_data["category_id"]):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Catégorie introuvable",
                )

        new_pub = update_data.get("publication_date", tender.publication_date)
        new_deadline = update_data.get(
            "submission_deadline", tender.submission_deadline
        )
        if new_pub and new_deadline and new_deadline < new_pub:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="La date limite de soumission ne peut pas précéder la date de publication",
            )

        if (
            "source_reference" in update_data
            and update_data["source_reference"]
            and update_data["source_reference"] != tender.source_reference
        ):
            duplicate = self.repo.get_by_source_ref(
                tender.source_name, update_data["source_reference"]
            )
            if duplicate and duplicate.id != tender.id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Un appel d'offres avec cette référence source existe déjà",
                )

        return self._apply_tracked_updates(
            tender=tender,
            update_data=update_data,
            actor=actor,
            change_type="updated",
            audit_action="tender.updated",
        )

    def update_technical_info(
        self, tender_id: uuid.UUID, payload: TenderTechnicalUpdate, actor: User
    ) -> TenderDetailPublic:
        tender = self.repo.get_by_id(tender_id)
        if not tender:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Appel d'offres introuvable",
            )

        update_data = payload.model_dump(exclude_unset=True)
        if "category_id" in update_data and update_data["category_id"] is not None:
            if not self.repo.get_category_by_id(update_data["category_id"]):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Catégorie introuvable",
                )

        return self._apply_tracked_updates(
            tender=tender,
            update_data=update_data,
            actor=actor,
            change_type="technical_updated",
            audit_action="tender.technical_updated",
        )

    def upsert_collected_tender(
        self,
        payload: CollectedTenderPayload,
        *,
        collection_run_id: uuid.UUID,
        source_name: str = TUNEPS_SOURCE_NAME,
    ) -> UpsertCollectedTenderResult:
        """
        Idempotent collector/importer upsert without requiring an authenticated User or raising HTTPException.
        Restricts source_name to ALLOWED_COLLECTED_SOURCE_NAMES ('tuneps', 'manual_import'),
        forces is_demo=False, protects human-curated fields (technical_notes, under_review/qualified),
        and marks amendments when submission_deadline, title, or description change on non-terminal tenders.
        """
        normalized_source = source_name.strip().lower()
        if normalized_source not in ALLOWED_COLLECTED_SOURCE_NAMES:
            raise TenderDomainError(
                f"Unsupported collector source_name: {source_name}"
            )

        if payload.category_id is not None:
            if not self.repo.get_category_by_id(payload.category_id):
                raise TenderDomainError(f"Unknown category_id: {payload.category_id}")

        normalized_title = payload.title.strip()
        normalized_ref = payload.reference_number.strip()
        normalized_buyer = payload.public_buyer.strip()
        normalized_source_ref = (
            payload.source_reference.strip()
            if payload.source_reference and payload.source_reference.strip()
            else None
        )
        fingerprint = compute_dedup_fingerprint(
            normalized_source,
            normalized_ref,
            normalized_buyer,
            normalized_title,
        )

        existing: Tender | None = None
        if normalized_source_ref is not None:
            existing = self.repo.get_by_source_ref(
                normalized_source,
                normalized_source_ref,
                notice_type=payload.notice_type,
            )
        else:
            matches = self.repo.get_by_dedup_fingerprint(
                normalized_source, fingerprint
            )
            if len(matches) > 1:
                return UpsertCollectedTenderResult(
                    action=UpsertAction.NEEDS_REVIEW,
                    tender_id=None,
                    reason="Multiple tenders share the same dedup_fingerprint without source_reference",
                )
            if len(matches) == 1:
                if matches[0].source_reference is not None:
                    return UpsertCollectedTenderResult(
                        action=UpsertAction.NEEDS_REVIEW,
                        tender_id=matches[0].id,
                        reason="Matched tender by fingerprint already has a distinct source_reference",
                    )
                existing = matches[0]

        now = get_datetime_utc()
        if existing is None:
            tender = Tender(
                title=normalized_title,
                reference_number=normalized_ref,
                public_buyer=normalized_buyer,
                description=payload.description,
                category_id=payload.category_id,
                publication_date=payload.publication_date,
                submission_deadline=payload.submission_deadline,
                location=payload.location,
                estimated_budget=payload.estimated_budget,
                currency=payload.currency,
                source_name=normalized_source,
                notice_type=payload.notice_type,
                source_url=payload.source_url,
                source_reference=normalized_source_ref,
                dedup_fingerprint=fingerprint,
                status=payload.status,
                is_demo=False,
                last_collected_at=now,
                created_at=now,
                updated_at=now,
            )
            self.repo.save_tender(tender)
            if tender.category_id is None:
                ClassificationService(self.session).reclassify_tender(
                    tender, commit=False
                )
            self.repo.add_history(
                [
                    TenderUpdate(
                        tender_id=tender.id,
                        collection_run_id=collection_run_id,
                        changed_by_user_id=None,
                        changed_by_email=None,
                        change_type="collected_created",
                        field_name=None,
                        old_value=None,
                        new_value=tender.reference_number,
                        summary=f"Collecte initiale ({normalized_source}: {tender.reference_number})",
                        detected_at=now,
                    )
                ]
            )
            self.session.add(
                AuditLog(
                    actor_user_id=None,
                    action="tender.collected_created",
                    entity_type="tender",
                    entity_id=str(tender.id),
                    details={
                        "source_name": normalized_source,
                        "source_reference": tender.source_reference,
                        "collection_run_id": str(collection_run_id),
                    },
                )
            )
            self.session.commit()
            return UpsertCollectedTenderResult(
                action=UpsertAction.CREATED,
                tender_id=tender.id,
            )

        incoming_values: dict[str, object] = {
            "title": normalized_title,
            "reference_number": normalized_ref,
            "public_buyer": normalized_buyer,
            "description": payload.description,
            "category_id": (
                existing.category_id
                if payload.category_id is None and existing.category_id is not None
                else payload.category_id
            ),
            "publication_date": payload.publication_date,
            "submission_deadline": payload.submission_deadline,
            "location": payload.location,
            "estimated_budget": payload.estimated_budget,
            "currency": payload.currency,
            "source_url": payload.source_url,
            "source_reference": normalized_source_ref,
        }

        new_pub = existing.publication_date if payload.publication_date is None else payload.publication_date
        new_deadline = existing.submission_deadline if payload.submission_deadline is None else payload.submission_deadline
        if new_pub and new_deadline and new_deadline < new_pub:
            raise TenderDomainError(
                "submission_deadline cannot precede publication_date"
            )

        history_entries: list[TenderUpdate] = []
        changed_fields: list[str] = []
        for field_name, field_label in COLLECTOR_UPDATABLE_FIELDS:
            new_val = incoming_values[field_name]
            old_val = getattr(existing, field_name)
            old_str = _serialize_field_value(old_val)
            new_str = _serialize_field_value(new_val)
            if old_str != new_str:
                setattr(existing, field_name, new_val)
                changed_fields.append(field_name)
                entry_change_type = "collected_updated"
                if (
                    field_name == "submission_deadline"
                    and isinstance(old_val, datetime)
                    and isinstance(new_val, datetime)
                    and (
                        new_val.replace(tzinfo=UTC)
                        if new_val.tzinfo is None
                        else new_val.astimezone(UTC)
                    )
                    > (
                        old_val.replace(tzinfo=UTC)
                        if old_val.tzinfo is None
                        else old_val.astimezone(UTC)
                    )
                ):
                    entry_change_type = "deadline_extended"
                elif field_name in ("title", "description"):
                    entry_change_type = "amended"
                history_entries.append(
                    TenderUpdate(
                        tender_id=existing.id,
                        collection_run_id=collection_run_id,
                        changed_by_user_id=None,
                        changed_by_email=None,
                        change_type=entry_change_type,
                        field_name=field_name,
                        old_value=old_str,
                        new_value=new_str,
                        summary=f"Mise à jour collecteur ({field_label})",
                        detected_at=now,
                    )
                )

        amendment_triggered = any(
            field in AMENDMENT_TRIGGER_FIELDS for field in changed_fields
        )
        if (
            amendment_triggered
            and existing.status not in TERMINAL_STATUSES
            and existing.status not in HUMAN_PROTECTED_STATUSES
            and existing.status != TenderStatus.AMENDED
        ):
            old_status = existing.status
            existing.status = TenderStatus.AMENDED
            changed_fields.append("status")
            history_entries.append(
                TenderUpdate(
                    tender_id=existing.id,
                    collection_run_id=collection_run_id,
                    changed_by_user_id=None,
                    changed_by_email=None,
                    change_type="amended",
                    field_name="status",
                    old_value=old_status.value,
                    new_value=TenderStatus.AMENDED.value,
                    summary="Amendement détecté par le collecteur",
                    detected_at=now,
                )
            )

        existing.source_name = normalized_source
        existing.is_demo = False
        existing.last_collected_at = now
        if "title" in changed_fields or "description" in changed_fields:
            ClassificationService(self.session).reclassify_tender(
                existing, commit=False
            )

        if not history_entries:
            self.repo.save_tender(existing)
            self.session.commit()
            return UpsertCollectedTenderResult(
                action=UpsertAction.SKIPPED,
                tender_id=existing.id,
                changed_fields=[],
            )

        existing.updated_at = now
        existing.dedup_fingerprint = compute_dedup_fingerprint(
            existing.source_name,
            existing.reference_number,
            existing.public_buyer,
            existing.title,
        )
        self.repo.save_tender(existing)
        self.repo.add_history(history_entries)
        self.session.add(
            AuditLog(
                actor_user_id=None,
                action="tender.collected_updated",
                entity_type="tender",
                entity_id=str(existing.id),
                details={
                    "changed_fields": changed_fields,
                    "collection_run_id": str(collection_run_id),
                },
            )
        )
        self.session.commit()
        return UpsertCollectedTenderResult(
            action=UpsertAction.UPDATED,
            tender_id=existing.id,
            changed_fields=changed_fields,
        )

    def get_history(self, tender_id: uuid.UUID) -> list[TenderUpdatePublic]:
        tender = self.repo.get_by_id(tender_id)
        if not tender:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Appel d'offres introuvable",
            )
        history = self.repo.list_history(tender_id)
        return [TenderUpdatePublic.model_validate(entry) for entry in history]

    def _apply_tracked_updates(
        self,
        *,
        tender: Tender,
        update_data: dict[str, object],
        actor: User,
        change_type: str,
        audit_action: str,
    ) -> TenderDetailPublic:
        now = get_datetime_utc()
        history_entries: list[TenderUpdate] = []
        changed_fields: list[str] = []

        for field_name, field_label in TRACKED_FIELDS:
            if field_name not in update_data:
                continue
            new_val = update_data[field_name]
            old_val = getattr(tender, field_name)
            old_str = _serialize_field_value(old_val)
            new_str = _serialize_field_value(new_val)
            if old_str != new_str:
                setattr(tender, field_name, new_val)
                changed_fields.append(field_name)
                history_entries.append(
                    TenderUpdate(
                        tender_id=tender.id,
                        changed_by_user_id=actor.id,
                        changed_by_email=actor.email,
                        change_type=change_type,
                        field_name=field_name,
                        old_value=old_str,
                        new_value=new_str,
                        summary=f"Modification du champ {field_label}",
                        detected_at=now,
                    )
                )

        if history_entries:
            tender.updated_at = now
            tender.dedup_fingerprint = compute_dedup_fingerprint(
                tender.source_name,
                tender.reference_number,
                tender.public_buyer,
                tender.title,
            )
            self.repo.save_tender(tender)
            if tender.category_id is None:
                ClassificationService(self.session).reclassify_tender(
                    tender, commit=False
                )
            self.repo.add_history(history_entries)
            self.session.add(
                AuditLog(
                    actor_user_id=actor.id,
                    action=audit_action,
                    entity_type="tender",
                    entity_id=str(tender.id),
                    details={"changed_fields": changed_fields},
                )
            )
            self.session.commit()

        return self.get_tender_detail(tender.id)

    @staticmethod
    def _to_public(tender: Tender, documents_count: int) -> TenderPublic:
        category = (
            TenderCategoryPublic.model_validate(tender.category)
            if tender.category is not None
            else None
        )
        return TenderPublic(
            id=tender.id,
            title=tender.title,
            reference_number=tender.reference_number,
            public_buyer=tender.public_buyer,
            description=tender.description,
            category_id=tender.category_id,
            category=category,
            publication_date=tender.publication_date,
            submission_deadline=tender.submission_deadline,
            location=tender.location,
            estimated_budget=tender.estimated_budget,
            currency=tender.currency,
            source_name=tender.source_name,
            source_url=tender.source_url,
            source_reference=tender.source_reference,
            dedup_fingerprint=tender.dedup_fingerprint,
            status=tender.status,
            is_demo=tender.is_demo,
            technical_notes=tender.technical_notes,
            last_collected_at=tender.last_collected_at,
            created_at=tender.created_at,
            updated_at=tender.updated_at,
            documents_count=documents_count,
        )
