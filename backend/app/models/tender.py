import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Column, DateTime, Index, Numeric, Text, UniqueConstraint
from sqlalchemy import Enum as SAEnum
from sqlmodel import Field, Relationship, SQLModel

from app.models.common import get_datetime_utc


class NoticeType(StrEnum):
    TENDER = "tender"
    CONSULTATION = "consultation"
    PLANNED_PROJECT = "planned_project"


class TenderStatus(StrEnum):
    NEW = "new"
    UNDER_REVIEW = "under_review"
    QUALIFIED = "qualified"
    ACTIVE = "active"
    AMENDED = "amended"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class CollectionRunStatus(StrEnum):
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    BLOCKED = "blocked"


class TenderCategory(SQLModel, table=True):
    __tablename__ = "tender_category"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    code: str = Field(unique=True, index=True, max_length=64)
    name_fr: str = Field(max_length=150)
    name_en: str = Field(max_length=150)
    name_ar: str = Field(max_length=150)
    description: str | None = Field(default=None, max_length=500)
    keywords: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    is_active: bool = Field(default=True)
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )
    updated_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )

    tenders: list[Tender] = Relationship(back_populates="category")


class CollectionRun(SQLModel, table=True):
    __tablename__ = "collection_run"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    source_name: str = Field(index=True, max_length=64)
    status: CollectionRunStatus = Field(
        default=CollectionRunStatus.RUNNING,
        index=True,
        sa_type=SAEnum(
            CollectionRunStatus,
            native_enum=False,
            create_constraint=False,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            length=32,
        ),
    )
    started_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        index=True,
    )
    finished_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
    )
    tenders_found: int = Field(default=0)
    tenders_created: int = Field(default=0)
    tenders_updated: int = Field(default=0)
    tenders_skipped: int = Field(default=0)
    error_message: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    details: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )

    updates: list[TenderUpdate] = Relationship(back_populates="collection_run")


class Tender(SQLModel, table=True):
    __tablename__ = "tender"
    __table_args__ = (
        UniqueConstraint(
            "source_name",
            "notice_type",
            "source_reference",
            name="uq_tender_source_name_type_reference",
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    title: str = Field(index=True, max_length=500)
    reference_number: str = Field(index=True, max_length=128)
    public_buyer: str = Field(index=True, max_length=255)
    description: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    category_id: uuid.UUID | None = Field(
        default=None, foreign_key="tender_category.id", nullable=True, index=True
    )
    publication_date: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
        index=True,
    )
    submission_deadline: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
        index=True,
    )
    location: str | None = Field(default=None, index=True, max_length=150)
    estimated_budget: Decimal | None = Field(
        default=None,
        sa_column=Column(Numeric(16, 3), nullable=True),
    )
    currency: str = Field(default="TND", max_length=10)
    source_name: str = Field(default="tuneps", index=True, max_length=64)
    notice_type: str = Field(default=NoticeType.TENDER.value, index=True, max_length=32)
    source_url: str | None = Field(default=None, max_length=1024)
    source_reference: str | None = Field(default=None, index=True, max_length=255)
    dedup_fingerprint: str = Field(index=True, max_length=64)
    status: TenderStatus = Field(
        default=TenderStatus.NEW,
        index=True,
        sa_type=SAEnum(
            TenderStatus,
            native_enum=False,
            create_constraint=False,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            length=32,
        ),
    )
    is_demo: bool = Field(default=False, index=True)
    technical_notes: str | None = Field(
        default=None, sa_column=Column(Text, nullable=True)
    )
    last_collected_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
    )
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        index=True,
    )
    updated_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )

    category: TenderCategory | None = Relationship(back_populates="tenders")
    updates: list[TenderUpdate] = Relationship(
        back_populates="tender", cascade_delete=True
    )
    documents: list[TenderDocument] = Relationship(
        back_populates="tender", cascade_delete=True
    )
    category_links: list[TenderCategoryLink] = Relationship(
        back_populates="tender", cascade_delete=True
    )


class TenderCategoryLink(SQLModel, table=True):
    __tablename__ = "tender_category_link"
    __table_args__ = (
        Index(
            "ix_tender_category_link_category_tender",
            "category_id",
            "tender_id",
        ),
    )

    tender_id: uuid.UUID = Field(
        foreign_key="tender.id", primary_key=True, ondelete="CASCADE"
    )
    category_id: uuid.UUID = Field(
        foreign_key="tender_category.id", primary_key=True, ondelete="CASCADE"
    )
    source: str = Field(default="rule", max_length=16)
    matched_keywords: list[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )

    tender: Tender = Relationship(back_populates="category_links")
    category: TenderCategory = Relationship()


class TenderUpdate(SQLModel, table=True):
    __tablename__ = "tender_update"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tender_id: uuid.UUID = Field(
        foreign_key="tender.id", nullable=False, index=True, ondelete="CASCADE"
    )
    collection_run_id: uuid.UUID | None = Field(
        default=None, foreign_key="collection_run.id", nullable=True, index=True
    )
    changed_by_user_id: uuid.UUID | None = Field(
        default=None,
        foreign_key="user.id",
        nullable=True,
        index=True,
        ondelete="SET NULL",
    )
    changed_by_email: str | None = Field(default=None, max_length=255)
    change_type: str = Field(max_length=64)
    field_name: str | None = Field(default=None, max_length=100)
    old_value: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    new_value: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    summary: str = Field(max_length=500)
    detected_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        index=True,
    )

    tender: Tender = Relationship(back_populates="updates")
    collection_run: CollectionRun | None = Relationship(back_populates="updates")


class TenderDocument(SQLModel, table=True):
    __tablename__ = "tender_document"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tender_id: uuid.UUID = Field(
        foreign_key="tender.id", nullable=False, index=True, ondelete="CASCADE"
    )
    uploaded_by_id: uuid.UUID | None = Field(
        default=None,
        foreign_key="user.id",
        nullable=True,
        index=True,
        ondelete="SET NULL",
    )
    file_name: str = Field(max_length=255)
    document_type: str = Field(default="other", max_length=64)
    storage_backend: str = Field(default="local", max_length=32)
    source_url: str | None = Field(default=None, max_length=1024)
    local_path: str | None = Field(default=None, max_length=1024)
    mime_type: str | None = Field(default=None, max_length=128)
    file_size: int | None = Field(default=None)
    checksum_sha256: str | None = Field(default=None, index=True, max_length=64)
    page_count: int | None = Field(default=None)
    downloaded_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
    )
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )

    tender: Tender = Relationship(back_populates="documents")
