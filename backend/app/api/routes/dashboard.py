from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from sqlmodel import col, func, select

from app.api.deps import CurrentUser, SessionDep
from app.models import CollectionRun, Tender, TenderCategory, TenderStatus
from app.schemas import (
    DashboardBuyerCount,
    DashboardCategoryCount,
    DashboardSummary,
)

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def get_dashboard_summary(
    session: SessionDep, _current_user: CurrentUser
) -> DashboardSummary:
    """
    Return real database aggregates for the ENERP Dashboard.
    No fabricated or hardcoded tender metrics are returned.
    """
    now = datetime.now(UTC)
    upcoming_window = now + timedelta(days=14)

    total_tenders = session.exec(select(func.count()).select_from(Tender)).one()
    new_tenders = session.exec(
        select(func.count())
        .select_from(Tender)
        .where(Tender.status == TenderStatus.NEW)
    ).one()
    tenders_under_review = session.exec(
        select(func.count())
        .select_from(Tender)
        .where(Tender.status == TenderStatus.UNDER_REVIEW)
    ).one()
    qualified_tenders = session.exec(
        select(func.count())
        .select_from(Tender)
        .where(Tender.status == TenderStatus.QUALIFIED)
    ).one()
    expired_tenders = session.exec(
        select(func.count())
        .select_from(Tender)
        .where(
            (col(Tender.status) == TenderStatus.EXPIRED)
            | (
                col(Tender.submission_deadline).is_not(None)
                & (col(Tender.submission_deadline) < now)
            )
        )
    ).one()
    upcoming_deadlines = session.exec(
        select(func.count())
        .select_from(Tender)
        .where(
            col(Tender.submission_deadline).is_not(None)
            & (col(Tender.submission_deadline) >= now)
            & (col(Tender.submission_deadline) <= upcoming_window)
            & (
                col(Tender.status).in_(
                    [
                        TenderStatus.NEW,
                        TenderStatus.UNDER_REVIEW,
                        TenderStatus.QUALIFIED,
                        TenderStatus.ACTIVE,
                        TenderStatus.AMENDED,
                    ]
                )
            )
        )
    ).one()
    demo_tenders_count = session.exec(
        select(func.count())
        .select_from(Tender)
        .where(col(Tender.is_demo).is_(True))
    ).one()

    categories = session.exec(select(TenderCategory).order_by(TenderCategory.code)).all()
    category_counts_rows = session.exec(
        select(Tender.category_id, func.count(col(Tender.id))).group_by(
            col(Tender.category_id)
        )
    ).all()
    counts_by_cat_id = {
        cat_id: count for cat_id, count in category_counts_rows if cat_id is not None
    }
    by_category = [
        DashboardCategoryCount(
            code=cat.code,
            name_fr=cat.name_fr,
            count=counts_by_cat_id.get(cat.id, 0),
        )
        for cat in categories
    ]

    buyer_rows = session.exec(
        select(Tender.public_buyer, func.count(col(Tender.id)))
        .group_by(Tender.public_buyer)
        .order_by(func.count(col(Tender.id)).desc())
        .limit(10)
    ).all()
    by_public_buyer = [
        DashboardBuyerCount(public_buyer=buyer, count=count)
        for buyer, count in buyer_rows
    ]

    latest_run = session.exec(
        select(CollectionRun).order_by(col(CollectionRun.started_at).desc()).limit(1)
    ).first()

    return DashboardSummary(
        total_tenders=total_tenders,
        new_tenders=new_tenders,
        tenders_under_review=tenders_under_review,
        qualified_tenders=qualified_tenders,
        relevant_opportunities=qualified_tenders,
        tenders_requiring_review=tenders_under_review,
        upcoming_deadlines=upcoming_deadlines,
        expired_tenders=expired_tenders,
        demo_tenders_count=demo_tenders_count,
        by_category=by_category,
        by_public_buyer=by_public_buyer,
        last_sync_at=latest_run.finished_at or latest_run.started_at
        if latest_run
        else None,
        last_sync_status=latest_run.status if latest_run else None,
        last_sync_source=latest_run.source_name if latest_run else None,
    )
