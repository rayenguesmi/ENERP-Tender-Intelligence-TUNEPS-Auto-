import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.models.tender import CollectionRunStatus, TenderStatus
from app.schemas.tender import TenderCategoryPublic, TenderPublic


class CollectionRunPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_name: str
    status: CollectionRunStatus
    started_at: datetime
    finished_at: datetime | None = None
    tenders_found: int
    tenders_created: int
    tenders_updated: int
    tenders_skipped: int
    error_message: str | None = None
    details: dict[str, Any]


class CollectionRunsPublic(BaseModel):
    data: list[CollectionRunPublic]
    count: int
    page: int
    page_size: int


class CollectorProgressPublic(BaseModel):
    phase: str
    pages_read: int = 0
    requests_used: int = 0
    max_requests: int = 0
    tenders_found: int = 0
    tenders_created: int = 0
    tenders_updated: int = 0
    filtered_out: int = 0


class CollectorStatusPublic(BaseModel):
    enabled: bool
    is_running: bool
    is_blocked: bool
    latest_run: CollectionRunPublic | None = None
    last_success_at: datetime | None = None
    watermark: datetime | None = None
    progress: CollectorProgressPublic | None = None
    recent_runs: list[CollectionRunPublic] = []


class OpenTenderCategorySummary(BaseModel):
    id: uuid.UUID
    code: str
    name_fr: str
    name_en: str
    name_ar: str
    count: int


class OpenTenderItem(BaseModel):
    id: uuid.UUID
    reference_number: str
    title: str
    public_buyer: str
    publication_date: datetime | None = None
    submission_deadline: datetime | None = None
    days_left: int | None = None
    location: str | None = None
    source_url: str | None = None
    notice_type: str = "tender"
    status: TenderStatus
    categories: list[TenderCategoryPublic] = []
    is_new: bool = False
    is_modified: bool = False
    last_collected_at: datetime | None = None


class OpenTendersPublic(BaseModel):
    data: list[OpenTenderItem]
    count: int
    page: int
    page_size: int
    total_open: int
    uncategorized_count: int
    categories: list[OpenTenderCategorySummary]


class CollectorLivePublic(BaseModel):
    items: list[OpenTenderItem]
    server_time: datetime


class CollectionRunTenderItem(TenderPublic):
    change_type: Literal["created", "updated"]


class CollectionRunTendersPublic(BaseModel):
    data: list[CollectionRunTenderItem]
    count: int
    page: int
    page_size: int
