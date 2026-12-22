from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.models import (
    CollectionRun,
    CollectionRunStatus,
    Tender,
    TenderCategory,
    TenderDocument,
    TenderStatus,
    TenderUpdate,
)


def test_dashboard_summary_empty_and_real_counts(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    db: Session,
) -> None:
    empty_resp = client.get(
        f"{settings.API_V1_STR}/dashboard/summary",
        headers=normal_user_token_headers,
    )
    assert empty_resp.status_code == 200
    summary = empty_resp.json()
    assert summary["total_tenders"] == 0
    assert summary["new_tenders"] == 0
    assert summary["tenders_under_review"] == 0
    assert summary["qualified_tenders"] == 0
    assert summary["expired_tenders"] == 0
    assert summary["upcoming_deadlines"] == 0
    assert len(summary["by_category"]) == 7

    pv_cat = db.exec(
        select(TenderCategory).where(TenderCategory.code == "photovoltaic_solar")
    ).first()
    assert pv_cat is not None

    run = CollectionRun(
        source_name="tuneps",
        status=CollectionRunStatus.SUCCESS,
        tenders_found=3,
        tenders_created=3,
    )
    db.add(run)
    db.flush()

    now = datetime.now(UTC)
    t_new = Tender(
        title="Centrale photovoltaïque (TEST)",
        reference_number="AO-TEST-001",
        public_buyer="STEG",
        category_id=pv_cat.id,
        submission_deadline=now + timedelta(days=5),
        dedup_fingerprint="fp-test-001",
        status=TenderStatus.NEW,
        is_demo=True,
    )
    t_review = Tender(
        title="Station pompage (TEST)",
        reference_number="AO-TEST-002",
        public_buyer="SONEDE",
        category_id=pv_cat.id,
        submission_deadline=now + timedelta(days=8),
        dedup_fingerprint="fp-test-002",
        status=TenderStatus.UNDER_REVIEW,
        is_demo=False,
    )
    t_qualified = Tender(
        title="Armoire automatisme (TEST)",
        reference_number="AO-TEST-003",
        public_buyer="STEG",
        category_id=pv_cat.id,
        submission_deadline=now - timedelta(days=2),
        dedup_fingerprint="fp-test-003",
        status=TenderStatus.QUALIFIED,
        is_demo=False,
    )
    db.add_all([t_new, t_review, t_qualified])
    db.flush()

    db.add(
        TenderDocument(
            tender_id=t_new.id,
            file_name="cahier_charges.pdf",
            document_type="technical_spec",
        )
    )
    db.add(
        TenderUpdate(
            tender_id=t_new.id,
            collection_run_id=run.id,
            change_type="created",
            summary="Création initiale lors du test",
        )
    )
    db.commit()

    populated_resp = client.get(
        f"{settings.API_V1_STR}/dashboard/summary",
        headers=normal_user_token_headers,
    )
    assert populated_resp.status_code == 200
    data = populated_resp.json()
    assert data["total_tenders"] == 3
    assert data["new_tenders"] == 1
    assert data["tenders_under_review"] == 1
    assert data["qualified_tenders"] == 1
    assert data["upcoming_deadlines"] == 2
    assert data["expired_tenders"] == 1
    assert data["demo_tenders_count"] == 1
    assert data["last_sync_status"] == CollectionRunStatus.SUCCESS
    assert data["by_public_buyer"][0]["public_buyer"] == "STEG"
    assert data["by_public_buyer"][0]["count"] == 2

    db.delete(t_new)
    db.delete(t_review)
    db.delete(t_qualified)
    db.delete(run)
    db.commit()
