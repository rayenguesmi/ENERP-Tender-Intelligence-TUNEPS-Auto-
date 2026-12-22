import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import crud
from app.core.config import settings
from app.models import (
    CollectionRun,
    CollectionRunStatus,
    Role,
    RoleName,
    Tender,
    TenderCategory,
    TenderCategoryLink,
    UserCreate,
)
from app.services.classification_service import ClassificationService
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string


def _create_role_headers(
    client: TestClient, db: Session, role_name: RoleName
) -> dict[str, str]:
    role = db.exec(select(Role).where(Role.name == role_name)).first()
    assert role is not None
    email = random_email()
    password = random_lower_string()
    crud.create_user(
        session=db,
        user_create=UserCreate(email=email, password=password, role_id=role.id),
    )
    return user_authentication_headers(client=client, email=email, password=password)


def test_classification_fr_ar_en_multi_category_manual_preserved_and_idempotent(
    client: TestClient, db: Session
) -> None:
    cat_solar = db.exec(
        select(TenderCategory).where(TenderCategory.code == "photovoltaic_solar")
    ).first()
    cat_pump = db.exec(
        select(TenderCategory).where(TenderCategory.code == "pumping_hydraulics")
    ).first()
    assert cat_solar is not None and cat_pump is not None

    # Multi-category tender (solar + pumping, with accents)
    t_multi = Tender(
        title="Installation photovoltaïque et station de pompage solaire",
        reference_number=f"2026{uuid.uuid4().hex[:6]}",
        public_buyer="ANME",
        source_name="tuneps",
        source_reference=f"cls-{uuid.uuid4().hex[:6]}",
        dedup_fingerprint=uuid.uuid4().hex,
        submission_deadline=datetime.now(UTC) + timedelta(days=10),
    )
    t_uncat = Tender(
        title="Fourniture de mobilier de bureau",
        reference_number=f"2026{uuid.uuid4().hex[:6]}",
        public_buyer="Commune",
        source_name="tuneps",
        source_reference=f"cls-{uuid.uuid4().hex[:6]}",
        dedup_fingerprint=uuid.uuid4().hex,
        submission_deadline=datetime.now(UTC) + timedelta(days=10),
    )
    db.add(t_multi)
    db.add(t_uncat)
    db.commit()
    db.refresh(t_multi)
    db.refresh(t_uncat)

    # Add a manual link to t_uncat to verify it is NEVER overwritten by rule reclassification
    manual_link = TenderCategoryLink(
        tender_id=t_uncat.id,
        category_id=cat_solar.id,
        source="manual",
        matched_keywords=[],
    )
    db.add(manual_link)
    db.commit()

    svc = ClassificationService(db)
    ids_multi = svc.reclassify_tender(t_multi, commit=True)
    assert set(ids_multi) == {cat_solar.id, cat_pump.id}
    # Deterministic Tender.category_id = first by code ASC (photovoltaic_solar < pumping_hydraulics)
    assert t_multi.category_id == cat_solar.id

    # Idempotent reclassify via admin endpoint
    admin_headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)
    r_reclass = client.post(
        f"{settings.API_V1_STR}/tenders/reclassify?source_name=tuneps",
        headers=admin_headers,
    )
    assert r_reclass.status_code == 200
    assert r_reclass.json()["total"] >= 2

    # Manual link on t_uncat is preserved!
    links_uncat = db.exec(
        select(TenderCategoryLink).where(TenderCategoryLink.tender_id == t_uncat.id)
    ).all()
    assert len(links_uncat) == 1
    assert links_uncat[0].source == "manual"


def test_open_tenders_expired_excluded_not_deleted_counts_and_live(
    client: TestClient, db: Session
) -> None:
    now = datetime.now(UTC)
    cat_solar = db.exec(
        select(TenderCategory).where(TenderCategory.code == "photovoltaic_solar")
    ).first()
    cat_pump = db.exec(
        select(TenderCategory).where(TenderCategory.code == "pumping_hydraulics")
    ).first()
    assert cat_solar is not None and cat_pump is not None

    # Expired 1 minute ago -> must NOT appear in open-tenders, must NOT be deleted
    t_expired = Tender(
        title="Avis expiré solaire",
        reference_number=f"2026{uuid.uuid4().hex[:6]}",
        public_buyer="ANME",
        source_name="tuneps",
        source_reference=f"exp-{uuid.uuid4().hex[:6]}",
        dedup_fingerprint=uuid.uuid4().hex,
        submission_deadline=now - timedelta(minutes=1),
    )
    # Open multi-category tender (counts once in solar, once in pump, ONCE in total_open)
    t_open_multi = Tender(
        title="Pompage solaire ouvert",
        reference_number=f"2026{uuid.uuid4().hex[:6]}",
        public_buyer="ANME",
        source_name="tuneps",
        source_reference=f"opn-{uuid.uuid4().hex[:6]}",
        dedup_fingerprint=uuid.uuid4().hex,
        submission_deadline=now + timedelta(days=5),
    )
    db.add(t_expired)
    db.add(t_open_multi)
    db.commit()
    db.refresh(t_expired)
    db.refresh(t_open_multi)

    svc = ClassificationService(db)
    svc.reclassify_tender(t_expired, commit=True)
    svc.reclassify_tender(t_open_multi, commit=True)

    # Read-only user can access /open-tenders and /live (401 without token)
    assert client.get(f"{settings.API_V1_STR}/collector/open-tenders").status_code == 401
    ro_headers = _create_role_headers(client, db, RoleName.READ_ONLY)

    r_open = client.get(
        f"{settings.API_V1_STR}/collector/open-tenders?search={t_open_multi.reference_number}",
        headers=ro_headers,
    )
    assert r_open.status_code == 200
    body = r_open.json()
    assert body["count"] == 1
    assert body["data"][0]["reference_number"] == t_open_multi.reference_number
    assert len(body["data"][0]["categories"]) == 2

    # Expired tender is excluded from open-tenders AND still exists in DB
    r_exp = client.get(
        f"{settings.API_V1_STR}/collector/open-tenders?search={t_expired.reference_number}",
        headers=ro_headers,
    )
    assert r_exp.status_code == 200
    assert r_exp.json()["count"] == 0
    assert db.get(Tender, t_expired.id) is not None

    # /live returns t_open_multi since 1 hour ago
    since_iso = (now - timedelta(hours=1)).isoformat()
    r_live = client.get(
        f"{settings.API_V1_STR}/collector/live",
        params={"since": since_iso},
        headers=ro_headers,
    )
    assert r_live.status_code == 200
    live_refs = {i["reference_number"] for i in r_live.json()["items"]}
    assert t_open_multi.reference_number in live_refs
    assert t_expired.reference_number not in live_refs


def test_non_blocking_post_returns_running_and_409_when_active(
    client: TestClient, db: Session
) -> None:
    admin_headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)
    with (
        patch.object(settings, "TUNEPS_COLLECTOR_ENABLED", True),
        patch(
            "app.api.routes.collection_runs._run_tuneps_in_background",
            return_value=None,
        ),
    ):
        r_start = client.post(
            f"{settings.API_V1_STR}/collection-runs/tuneps",
            headers=admin_headers,
        )
        assert r_start.status_code == 200
        run_data = r_start.json()
        assert run_data["status"] == CollectionRunStatus.RUNNING

        # Second call while running -> 409
        r_conflict = client.post(
            f"{settings.API_V1_STR}/collection-runs/tuneps",
            headers=admin_headers,
        )
        assert r_conflict.status_code == 409

        # Status exposes progress
        r_status = client.get(
            f"{settings.API_V1_STR}/collector/status",
            headers=admin_headers,
        )
        assert r_status.status_code == 200
        assert r_status.json()["is_running"] is True
        assert r_status.json()["progress"] is not None

        # Cleanup running run
        run_obj = db.get(CollectionRun, uuid.UUID(run_data["id"]))
        if run_obj:
            run_obj.status = CollectionRunStatus.SUCCESS
            db.add(run_obj)
            db.commit()
