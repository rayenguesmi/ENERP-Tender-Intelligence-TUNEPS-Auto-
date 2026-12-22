import uuid
from datetime import datetime
from typing import Any, cast

from sqlalchemy import case
from sqlalchemy.orm import selectinload
from sqlmodel import Session, col, func, or_, select

from app.models import (
    Tender,
    TenderCategory,
    TenderDocument,
    TenderStatus,
    TenderUpdate,
)
from app.schemas.tender import SortOrder, TenderSortField


class TenderRepository:
    """Data-access layer for tenders, categories, documents, and immutable history."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_category_by_id(self, category_id: uuid.UUID) -> TenderCategory | None:
        return self.session.get(TenderCategory, category_id)

    def list_categories(self) -> list[TenderCategory]:
        statement = (
            select(TenderCategory)
            .where(col(TenderCategory.is_active).is_(True))
            .order_by(col(TenderCategory.code))
        )
        return list(self.session.exec(statement).all())

    def get_by_id(self, tender_id: uuid.UUID) -> Tender | None:
        statement = (
            select(Tender)
            .where(Tender.id == tender_id)
            .options(selectinload(cast(Any, Tender.category)))
        )
        return self.session.exec(statement).first()

    def get_detail_by_id(self, tender_id: uuid.UUID) -> Tender | None:
        statement = (
            select(Tender)
            .where(Tender.id == tender_id)
            .options(
                selectinload(cast(Any, Tender.category)),
                selectinload(cast(Any, Tender.documents)),
                selectinload(cast(Any, Tender.updates)),
            )
        )
        return self.session.exec(statement).first()

    def get_by_source_ref(
        self,
        source_name: str,
        source_reference: str,
        notice_type: str = "tender",
    ) -> Tender | None:
        statement = select(Tender).where(
            Tender.source_name == source_name,
            Tender.notice_type == notice_type,
            Tender.source_reference == source_reference,
        )
        return self.session.exec(statement).first()

    def get_by_dedup_fingerprint(
        self, source_name: str, dedup_fingerprint: str
    ) -> list[Tender]:
        """Fallback lookup by fingerprint when source_reference is absent."""
        statement = (
            select(Tender)
            .where(
                Tender.source_name == source_name,
                Tender.dedup_fingerprint == dedup_fingerprint,
                col(Tender.is_demo).is_(False),
            )
            .order_by(col(Tender.created_at).asc())
        )
        return list(self.session.exec(statement).all())

    def list_tenders(
        self,
        *,
        search: str | None = None,
        category_id: uuid.UUID | None = None,
        status: TenderStatus | None = None,
        source_name: str | None = None,
        notice_type: str | None = None,
        pub_date_from: datetime | None = None,
        pub_date_to: datetime | None = None,
        deadline_from: datetime | None = None,
        deadline_to: datetime | None = None,
        is_demo: bool | None = None,
        sort_by: TenderSortField = TenderSortField.CREATED_AT,
        sort_order: SortOrder = SortOrder.DESC,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[Tender], int, dict[uuid.UUID, int]]:
        filters: list[Any] = []

        if search:
            term = f"%{search.strip()}%"
            filters.append(
                or_(
                    col(Tender.title).ilike(term),
                    col(Tender.reference_number).ilike(term),
                    col(Tender.public_buyer).ilike(term),
                )
            )
        if category_id is not None:
            filters.append(Tender.category_id == category_id)
        if status is not None:
            filters.append(Tender.status == status)
        if source_name is not None and source_name.strip():
            filters.append(col(Tender.source_name) == source_name.strip().lower())
        if notice_type is not None and notice_type.strip():
            filters.append(col(Tender.notice_type) == notice_type.strip().lower())
        if pub_date_from is not None:
            filters.append(
                col(Tender.publication_date).is_not(None)
                & (col(Tender.publication_date) >= pub_date_from)
            )
        if pub_date_to is not None:
            filters.append(
                col(Tender.publication_date).is_not(None)
                & (col(Tender.publication_date) <= pub_date_to)
            )
        if deadline_from is not None:
            filters.append(
                col(Tender.submission_deadline).is_not(None)
                & (col(Tender.submission_deadline) >= deadline_from)
            )
        if deadline_to is not None:
            filters.append(
                col(Tender.submission_deadline).is_not(None)
                & (col(Tender.submission_deadline) <= deadline_to)
            )
        if is_demo is not None:
            filters.append(col(Tender.is_demo).is_(is_demo))

        count_stmt = select(func.count()).select_from(Tender)
        for cond in filters:
            count_stmt = count_stmt.where(cond)
        total_count = self.session.exec(count_stmt).one()

        sort_column_map: dict[TenderSortField, Any] = {
            TenderSortField.CREATED_AT: col(Tender.created_at),
            TenderSortField.UPDATED_AT: col(Tender.updated_at),
            TenderSortField.PUBLICATION_DATE: col(Tender.publication_date),
            TenderSortField.SUBMISSION_DEADLINE: col(Tender.submission_deadline),
            TenderSortField.TITLE: col(Tender.title),
            TenderSortField.REFERENCE_NUMBER: col(Tender.reference_number),
            TenderSortField.PUBLIC_BUYER: col(Tender.public_buyer),
            TenderSortField.ESTIMATED_BUDGET: col(Tender.estimated_budget),
            TenderSortField.STATUS: col(Tender.status),
        }
        sort_col = sort_column_map[sort_by]
        order_expr = sort_col.asc() if sort_order == SortOrder.ASC else sort_col.desc()

        list_stmt = (
            select(Tender)
            .options(selectinload(cast(Any, Tender.category)))
        )
        for cond in filters:
            list_stmt = list_stmt.where(cond)
        list_stmt = list_stmt.order_by(order_expr, col(Tender.id).asc()).offset(skip).limit(limit)
        tenders = list(self.session.exec(list_stmt).all())
        doc_counts = self._get_doc_counts([t.id for t in tenders])
        return tenders, total_count, doc_counts

    def list_tenders_for_run(
        self,
        run_id: uuid.UUID,
        *,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[tuple[Tender, bool]], int, dict[uuid.UUID, int]]:
        """Return deduplicated tenders created or updated by a collection run."""
        count_stmt = select(func.count(func.distinct(col(TenderUpdate.tender_id)))).where(
            col(TenderUpdate.collection_run_id) == run_id
        )
        total_count = self.session.exec(count_stmt).one()

        is_created_expr = func.max(
            case((col(TenderUpdate.change_type) == "collected_created", 1), else_=0)
        ).label("is_created")
        last_detected_expr = func.max(col(TenderUpdate.detected_at)).label("last_detected")

        run_updates = (
            select(
                col(TenderUpdate.tender_id).label("tender_id"),
                is_created_expr,
                last_detected_expr,
            )
            .where(col(TenderUpdate.collection_run_id) == run_id)
            .group_by(col(TenderUpdate.tender_id))
            .subquery()
        )

        stmt = (
            select(Tender, run_updates.c.is_created)
            .join(run_updates, col(Tender.id) == run_updates.c.tender_id)
            .options(selectinload(cast(Any, Tender.category)))
            .order_by(run_updates.c.last_detected.desc(), col(Tender.id).asc())
            .offset(skip)
            .limit(limit)
        )
        rows = list(self.session.exec(stmt).all())
        items = [(tender, bool(is_created)) for tender, is_created in rows]
        doc_counts = self._get_doc_counts([tender.id for tender, _ in items])
        return items, total_count, doc_counts

    def _get_doc_counts(self, tender_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not tender_ids:
            return {}
        doc_rows = self.session.exec(
            select(TenderDocument.tender_id, func.count(col(TenderDocument.id)))
            .where(col(TenderDocument.tender_id).in_(tender_ids))
            .group_by(col(TenderDocument.tender_id))
        ).all()
        return dict(doc_rows)

    def save_tender(self, tender: Tender) -> Tender:
        self.session.add(tender)
        self.session.flush()
        return tender

    def add_history(self, entries: list[TenderUpdate]) -> None:
        for entry in entries:
            self.session.add(entry)

    def list_history(self, tender_id: uuid.UUID) -> list[TenderUpdate]:
        statement = (
            select(TenderUpdate)
            .where(TenderUpdate.tender_id == tender_id)
            .order_by(col(TenderUpdate.detected_at).desc(), col(TenderUpdate.id).desc())
        )
        return list(self.session.exec(statement).all())

    def add_document(self, document: TenderDocument) -> TenderDocument:
        self.session.add(document)
        self.session.flush()
        return document

    def get_document(
        self, tender_id: uuid.UUID, document_id: uuid.UUID
    ) -> TenderDocument | None:
        statement = select(TenderDocument).where(
            TenderDocument.id == document_id,
            TenderDocument.tender_id == tender_id,
        )
        return self.session.exec(statement).first()

    def list_documents(self, tender_id: uuid.UUID) -> list[TenderDocument]:
        statement = (
            select(TenderDocument)
            .where(TenderDocument.tender_id == tender_id)
            .order_by(col(TenderDocument.created_at).desc())
        )
        return list(self.session.exec(statement).all())

    def delete_document(self, document: TenderDocument) -> None:
        self.session.delete(document)

    def delete_tender(self, tender: Tender) -> None:
        self.session.delete(tender)
