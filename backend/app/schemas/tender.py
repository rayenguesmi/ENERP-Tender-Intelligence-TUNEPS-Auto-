import uuid
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.tender import TenderStatus


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class TenderSortField(StrEnum):
    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"
    PUBLICATION_DATE = "publication_date"
    SUBMISSION_DEADLINE = "submission_deadline"
    TITLE = "title"
    REFERENCE_NUMBER = "reference_number"
    PUBLIC_BUYER = "public_buyer"
    ESTIMATED_BUDGET = "estimated_budget"
    STATUS = "status"


class SortOrder(StrEnum):
    ASC = "asc"
    DESC = "desc"


class TenderCategoryPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name_fr: str
    name_en: str
    name_ar: str
    description: str | None = None


class TenderDocumentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tender_id: uuid.UUID
    uploaded_by_id: uuid.UUID | None = None
    file_name: str
    document_type: str
    storage_backend: str
    mime_type: str | None = None
    file_size: int | None = None
    checksum_sha256: str | None = None
    page_count: int | None = None
    source_url: str | None = None
    downloaded_at: datetime | None = None
    created_at: datetime


class TenderUpdatePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tender_id: uuid.UUID
    collection_run_id: uuid.UUID | None = None
    changed_by_user_id: uuid.UUID | None = None
    changed_by_email: str | None = None
    change_type: str
    field_name: str | None = None
    old_value: str | None = None
    new_value: str | None = None
    summary: str
    detected_at: datetime


class TenderCreate(BaseModel):
    title: str = Field(min_length=3, max_length=500)
    reference_number: str = Field(min_length=1, max_length=128)
    public_buyer: str = Field(min_length=2, max_length=255)
    description: str | None = None
    category_id: uuid.UUID | None = None
    publication_date: datetime | None = None
    submission_deadline: datetime | None = None
    location: str | None = Field(default=None, max_length=150)
    estimated_budget: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="TND", max_length=10)
    source_name: str = Field(default="manual", max_length=64)
    source_url: str | None = Field(default=None, max_length=1024)
    source_reference: str | None = Field(default=None, max_length=255)
    status: TenderStatus = TenderStatus.NEW
    technical_notes: str | None = None
    is_demo: bool = False

    @model_validator(mode="after")
    def _validate_dates(self) -> Self:
        if self.publication_date and self.submission_deadline:
            if _ensure_utc(self.submission_deadline) < _ensure_utc(
                self.publication_date
            ):
                raise ValueError(
                    "Submission deadline cannot be earlier than publication date."
                )
        return self


class TenderUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=500)
    reference_number: str | None = Field(default=None, min_length=1, max_length=128)
    public_buyer: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = None
    category_id: uuid.UUID | None = None
    publication_date: datetime | None = None
    submission_deadline: datetime | None = None
    location: str | None = Field(default=None, max_length=150)
    estimated_budget: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=10)
    source_url: str | None = Field(default=None, max_length=1024)
    source_reference: str | None = Field(default=None, max_length=255)
    status: TenderStatus | None = None
    technical_notes: str | None = None

    @model_validator(mode="after")
    def _validate_dates(self) -> Self:
        if self.publication_date and self.submission_deadline:
            if _ensure_utc(self.submission_deadline) < _ensure_utc(
                self.publication_date
            ):
                raise ValueError(
                    "Submission deadline cannot be earlier than publication date."
                )
        return self


class TenderTechnicalUpdate(BaseModel):
    technical_notes: str | None = None
    category_id: uuid.UUID | None = None
    description: str | None = None


class TenderPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    reference_number: str
    public_buyer: str
    description: str | None = None
    category_id: uuid.UUID | None = None
    category: TenderCategoryPublic | None = None
    publication_date: datetime | None = None
    submission_deadline: datetime | None = None
    location: str | None = None
    estimated_budget: Decimal | None = None
    currency: str
    source_name: str
    notice_type: str = "tender"
    source_url: str | None = None
    source_reference: str | None = None
    dedup_fingerprint: str
    status: TenderStatus
    is_demo: bool
    technical_notes: str | None = None
    last_collected_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    documents_count: int = 0


class TenderDetailPublic(TenderPublic):
    documents: list[TenderDocumentPublic] = Field(default_factory=list)
    history: list[TenderUpdatePublic] = Field(default_factory=list)


class TendersPublic(BaseModel):
    data: list[TenderPublic]
    count: int
    page: int
    page_size: int


class UpsertAction(StrEnum):
    CREATED = "created"
    UPDATED = "updated"
    SKIPPED = "skipped"
    NEEDS_REVIEW = "needs_review"


class CollectedTenderPayload(BaseModel):
    """Normalized tender payload produced by an external procurement collector."""

    title: str = Field(min_length=3, max_length=500)
    reference_number: str = Field(min_length=2, max_length=128)
    public_buyer: str = Field(min_length=2, max_length=255)
    description: str | None = None
    category_id: uuid.UUID | None = None
    publication_date: datetime | None = None
    submission_deadline: datetime | None = None
    location: str | None = Field(default=None, max_length=150)
    estimated_budget: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="TND", max_length=10)
    source_url: str | None = Field(default=None, max_length=1024)
    source_reference: str | None = Field(default=None, max_length=255)
    source_name: str = Field(default="tuneps", max_length=64)
    notice_type: str = Field(default="tender", max_length=32)
    is_demo: bool = False
    status: TenderStatus = TenderStatus.NEW

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        if self.publication_date and self.submission_deadline:
            if _ensure_utc(self.submission_deadline) < _ensure_utc(
                self.publication_date
            ):
                raise ValueError(
                    "submission_deadline cannot precede publication_date"
                )
        return self


class UpsertCollectedTenderResult(BaseModel):
    action: UpsertAction
    tender_id: uuid.UUID | None = None
    changed_fields: list[str] = Field(default_factory=list)
    reason: str | None = None
