import uuid
from enum import StrEnum

from pydantic import BaseModel, Field

from app.models.tender import CollectionRunStatus


class ImportRowOutcome(StrEnum):
    CREATED = "created"
    UPDATED = "updated"
    SKIPPED = "skipped"
    NEEDS_REVIEW = "needs_review"
    ERROR = "error"


class ImportRowResult(BaseModel):
    row_number: int
    reference_number: str | None = None
    title: str | None = None
    outcome: ImportRowOutcome
    tender_id: uuid.UUID | None = None
    changed_fields: list[str] = Field(default_factory=list)
    message: str | None = None


class TenderImportResponse(BaseModel):
    dry_run: bool
    collection_run_id: uuid.UUID | None = None
    collection_run_status: CollectionRunStatus | None = None
    total_rows: int
    created_count: int
    updated_count: int
    skipped_count: int
    needs_review_count: int
    error_count: int
    rows: list[ImportRowResult] = Field(default_factory=list)
