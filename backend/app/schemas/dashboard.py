from datetime import datetime

from pydantic import BaseModel


class DashboardCategoryCount(BaseModel):
    code: str
    name_fr: str
    count: int


class DashboardBuyerCount(BaseModel):
    public_buyer: str
    count: int


class DashboardSummary(BaseModel):
    total_tenders: int
    new_tenders: int
    tenders_under_review: int
    qualified_tenders: int
    relevant_opportunities: int
    tenders_requiring_review: int
    upcoming_deadlines: int
    expired_tenders: int
    demo_tenders_count: int
    by_category: list[DashboardCategoryCount]
    by_public_buyer: list[DashboardBuyerCount]
    last_sync_at: datetime | None = None
    last_sync_status: str | None = None
    last_sync_source: str | None = None
