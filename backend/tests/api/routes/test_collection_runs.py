import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, delete, select

from app import crud
from app.core.config import settings
from app.models import (
    AuditLog,
    CollectionRun,
    CollectionRunStatus,
    Role,
    RoleName,
    Tender,
    TenderStatus,
    TenderUpdate,
    UserCreate,
)
from app.schemas import CollectedTenderPayload, UpsertAction
from app.services.collection_run_service import (
    CollectionRunAlreadyRunningError,
    CollectionRunService,
)
from app.services.tender_service import (
    TenderDomainError,
    TenderService,
    compute_dedup_fingerprint,
)
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string


@pytest.fixture(autouse=True)
def _cleanup_collection_test_data(db: Session) -> Generator[None]:
    yield
    db.exec(delete(TenderUpdate))
    db.exec(delete(Tender))
    db.exec(delete(CollectionRun))
    db.exec(delete(AuditLog).where(AuditLog.entity_type == "tender"))  # type: ignore[arg-type]
    db.commit()


def _create_role_headers(
    client: TestClient, db: Session, role_name: RoleName
) -> dict[str, str]:
    role = db.exec(select(Role).where(Role.name == role_name)).first()
    assert role is not None
    email = random_email()
    password = random_lower_string()
    crud.create_user(
        session=db,
        user_create=UserCreate(
            email=email,
            password=password,
            role_id=role.id,
            is_superuser=(role_name == RoleName.ADMINISTRATOR),
        ),
    )
    return user_authentication_headers(client=client, email=email, password=password)


def _create_collection_run(
    db: Session,
    *,
    source_name: str = "tuneps",
    status: CollectionRunStatus = CollectionRunStatus.SUCCESS,
) -> CollectionRun:
    run = CollectionRun(source_name=source_name, status=status)
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def test_upsert_collected_tender_create_idempotent_and_amendment(db: Session) -> None:
    run_1 = _create_collection_run(db, status=CollectionRunStatus.RUNNING)
    service = TenderService(db)
    pub_date = datetime.now(UTC) - timedelta(days=1)
    deadline_1 = datetime.now(UTC) + timedelta(days=15)
    source_ref = f"TUNEPS-{uuid.uuid4().hex[:10]}"

    payload = CollectedTenderPayload(
        title="Centrale photovoltaïque 200 kWc",
        reference_number=f"AO-{uuid.uuid4().hex[:8]}",
        public_buyer="STEG",
        description="Fourniture et installation",
        publication_date=pub_date,
        submission_deadline=deadline_1,
        location="Tunis",
        estimated_budget=Decimal("350000.000"),
        source_url="https://www.tuneps.tn/portail/offres/123",
        source_reference=source_ref,
    )

    res_create = service.upsert_collected_tender(payload, collection_run_id=run_1.id)
    assert res_create.action == UpsertAction.CREATED
    assert res_create.tender_id is not None

    tender = db.get(Tender, res_create.tender_id)
    assert tender is not None
    assert tender.source_name == "tuneps"
    assert tender.is_demo is False
    assert tender.last_collected_at is not None
    assert tender.status == TenderStatus.NEW

    updates_after_create = list(
        db.exec(select(TenderUpdate).where(TenderUpdate.tender_id == tender.id)).all()
    )
    assert len(updates_after_create) == 1
    assert updates_after_create[0].changed_by_user_id is None
    assert updates_after_create[0].collection_run_id == run_1.id
    assert updates_after_create[0].change_type == "collected_created"

    audits_after_create = list(
        db.exec(
            select(AuditLog).where(
                AuditLog.entity_type == "tender",
                AuditLog.entity_id == str(tender.id),
            )
        ).all()
    )
    assert len(audits_after_create) == 1
    assert audits_after_create[0].actor_user_id is None
    assert audits_after_create[0].action == "tender.collected_created"

    # Idempotent re-run -> SKIPPED, no new history entry
    run_2 = _create_collection_run(db)
    prev_collected_at = tender.last_collected_at
    res_skip = service.upsert_collected_tender(payload, collection_run_id=run_2.id)
    assert res_skip.action == UpsertAction.SKIPPED
    assert res_skip.tender_id == tender.id
    assert res_skip.changed_fields == []
    db.refresh(tender)
    assert tender.last_collected_at is not None
    assert tender.last_collected_at >= prev_collected_at
    assert (
        len(
            list(
                db.exec(
                    select(TenderUpdate).where(TenderUpdate.tender_id == tender.id)
                ).all()
            )
        )
        == 1
    )

    # Deadline extension -> UPDATED + status becomes AMENDED
    run_3 = _create_collection_run(db)
    amended_payload = payload.model_copy(
        update={
            "submission_deadline": deadline_1 + timedelta(days=7),
            "description": "Fourniture, installation et maintenance",
        }
    )
    res_update = service.upsert_collected_tender(
        amended_payload, collection_run_id=run_3.id
    )
    assert res_update.action == UpsertAction.UPDATED
    assert set(res_update.changed_fields) == {
        "submission_deadline",
        "description",
        "status",
    }
    db.refresh(tender)
    assert tender.status == TenderStatus.AMENDED

    updates_after_amend = list(
        db.exec(select(TenderUpdate).where(TenderUpdate.tender_id == tender.id)).all()
    )
    assert len(updates_after_amend) == 4
    assert all(u.changed_by_user_id is None for u in updates_after_amend)
    assert any(
        u.collection_run_id == run_3.id and u.change_type == "amended"
        for u in updates_after_amend
    )


def test_upsert_collected_tender_forces_tuneps_and_non_demo(db: Session) -> None:
    run = _create_collection_run(db)
    service = TenderService(db)
    payload = CollectedTenderPayload(
        title="Onduleurs triphasés 100 kVA",
        reference_number=f"AO-{uuid.uuid4().hex[:8]}",
        public_buyer="ANME",
        source_reference=f"TUNEPS-FORCE-{uuid.uuid4().hex[:8]}",
        source_name="custom_portal",
        is_demo=True,
    )

    res = service.upsert_collected_tender(payload, collection_run_id=run.id)
    assert res.action == UpsertAction.CREATED
    assert res.tender_id is not None
    tender = db.get(Tender, res.tender_id)
    assert tender is not None
    assert tender.source_name == "tuneps"
    assert tender.is_demo is False


def test_upsert_collected_tender_needs_review_on_multiple_fingerprint_matches(
    db: Session,
) -> None:
    run = _create_collection_run(db)
    service = TenderService(db)
    ref = f"AO-DUP-FP-{uuid.uuid4().hex[:8]}"
    buyer = "CRDA Kairouan"
    title = "Équipement forage profond"
    fp = compute_dedup_fingerprint("tuneps", ref, buyer, title)

    for _ in range(2):
        db.add(
            Tender(
                title=title,
                reference_number=ref,
                public_buyer=buyer,
                source_name="tuneps",
                source_reference=None,
                dedup_fingerprint=fp,
                is_demo=False,
            )
        )
    db.commit()

    payload = CollectedTenderPayload(
        title=title,
        reference_number=ref,
        public_buyer=buyer,
        source_reference=None,
    )
    res = service.upsert_collected_tender(payload, collection_run_id=run.id)
    assert res.action == UpsertAction.NEEDS_REVIEW
    assert res.tender_id is None


def test_upsert_collected_tender_needs_review_when_fingerprint_match_has_source_reference(
    db: Session,
) -> None:
    run = _create_collection_run(db)
    service = TenderService(db)
    ref = f"AO-REF-MISMATCH-{uuid.uuid4().hex[:8]}"
    buyer = "SONEDE"
    title = "Station de filtration membranaire"
    fp = compute_dedup_fingerprint("tuneps", ref, buyer, title)

    existing = Tender(
        title=title,
        reference_number=ref,
        public_buyer=buyer,
        source_name="tuneps",
        source_reference=f"TUNEPS-EXISTING-{uuid.uuid4().hex[:6]}",
        dedup_fingerprint=fp,
        is_demo=False,
    )
    db.add(existing)
    db.commit()
    db.refresh(existing)

    payload_without_ref = CollectedTenderPayload(
        title=title,
        reference_number=ref,
        public_buyer=buyer,
        source_reference=None,
    )
    res = service.upsert_collected_tender(payload_without_ref, collection_run_id=run.id)
    assert res.action == UpsertAction.NEEDS_REVIEW
    assert res.tender_id == existing.id


def test_upsert_collected_tender_preserves_under_review_and_qualified_on_deadline_change(
    db: Session,
) -> None:
    run_1 = _create_collection_run(db)
    service = TenderService(db)

    for protected_status in (TenderStatus.UNDER_REVIEW, TenderStatus.QUALIFIED):
        source_ref = f"TUNEPS-HUM-{protected_status.value}-{uuid.uuid4().hex[:6]}"
        initial_deadline = datetime.now(UTC) + timedelta(days=15)
        new_deadline = initial_deadline + timedelta(days=10)
        base_payload = CollectedTenderPayload(
            title=f"Système pompage {protected_status.value}",
            reference_number=f"AO-{uuid.uuid4().hex[:8]}",
            public_buyer="SONEDE",
            submission_deadline=initial_deadline,
            source_reference=source_ref,
        )
        created = service.upsert_collected_tender(
            base_payload, collection_run_id=run_1.id
        )
        assert created.tender_id is not None
        tender = db.get(Tender, created.tender_id)
        assert tender is not None
        tender.status = protected_status
        db.add(tender)
        db.commit()

        run_2 = _create_collection_run(db)
        updated = service.upsert_collected_tender(
            base_payload.model_copy(update={"submission_deadline": new_deadline}),
            collection_run_id=run_2.id,
        )
        assert updated.action == UpsertAction.UPDATED
        assert "submission_deadline" in updated.changed_fields
        assert "status" not in updated.changed_fields

        db.refresh(tender)
        assert tender.submission_deadline is not None
        assert tender.submission_deadline == new_deadline
        assert tender.status == protected_status

        deadline_updates = list(
            db.exec(
                select(TenderUpdate).where(
                    TenderUpdate.tender_id == tender.id,
                    TenderUpdate.field_name == "submission_deadline",
                )
            ).all()
        )
        assert len(deadline_updates) == 1
        assert deadline_updates[0].collection_run_id == run_2.id
        assert deadline_updates[0].changed_by_user_id is None


def test_upsert_collected_tender_preserves_closed_cancelled_and_expired_statuses(
    db: Session,
) -> None:
    run_1 = _create_collection_run(db)
    service = TenderService(db)

    for terminal_status in (
        TenderStatus.CLOSED,
        TenderStatus.CANCELLED,
        TenderStatus.EXPIRED,
    ):
        source_ref = f"TUNEPS-TERM-{terminal_status.value}-{uuid.uuid4().hex[:6]}"
        base_payload = CollectedTenderPayload(
            title=f"Lot électrique {terminal_status.value}",
            reference_number=f"AO-{uuid.uuid4().hex[:8]}",
            public_buyer="STEG",
            submission_deadline=datetime.now(UTC) + timedelta(days=10),
            source_reference=source_ref,
        )
        created = service.upsert_collected_tender(
            base_payload, collection_run_id=run_1.id
        )
        assert created.tender_id is not None
        tender = db.get(Tender, created.tender_id)
        assert tender is not None
        tender.status = terminal_status
        db.add(tender)
        db.commit()

        run_2 = _create_collection_run(db)
        res = service.upsert_collected_tender(
            base_payload.model_copy(
                update={"title": f"Lot électrique {terminal_status.value} rectifié"}
            ),
            collection_run_id=run_2.id,
        )
        assert res.action == UpsertAction.UPDATED
        assert "status" not in res.changed_fields
        db.refresh(tender)
        assert tender.status == terminal_status


def test_upsert_collected_tender_never_modifies_technical_notes(db: Session) -> None:
    run_1 = _create_collection_run(db)
    service = TenderService(db)
    source_ref = f"TUNEPS-NOTES-{uuid.uuid4().hex[:8]}"
    base_payload = CollectedTenderPayload(
        title="Armoire automatisme SCADA",
        reference_number=f"AO-{uuid.uuid4().hex[:8]}",
        public_buyer="ONAS",
        description="Version 1",
        source_reference=source_ref,
    )
    created = service.upsert_collected_tender(base_payload, collection_run_id=run_1.id)
    assert created.tender_id is not None
    tender = db.get(Tender, created.tender_id)
    assert tender is not None

    human_note = "Vérifier compatibilité API Siemens S7-1500"
    tender.technical_notes = human_note
    db.add(tender)
    db.commit()

    run_2 = _create_collection_run(db)
    res = service.upsert_collected_tender(
        base_payload.model_copy(update={"description": "Version 2"}),
        collection_run_id=run_2.id,
    )
    assert res.action == UpsertAction.UPDATED
    assert "technical_notes" not in res.changed_fields
    db.refresh(tender)
    assert tender.technical_notes == human_note


def test_upsert_collected_tender_fingerprint_fallback_and_domain_error(
    db: Session,
) -> None:
    run = _create_collection_run(db)
    service = TenderService(db)
    ref = f"AO-NO-SRCREF-{uuid.uuid4().hex[:8]}"
    buyer = "CRDA Béja"
    title = "Pompe immergée 45 kW"

    payload_no_ref = CollectedTenderPayload(
        title=title,
        reference_number=ref,
        public_buyer=buyer,
        description="Premier passage",
        source_reference=None,
    )
    res1 = service.upsert_collected_tender(payload_no_ref, collection_run_id=run.id)
    assert res1.action == UpsertAction.CREATED
    assert res1.tender_id is not None

    res2 = service.upsert_collected_tender(
        payload_no_ref.model_copy(update={"description": "Description enrichie"}),
        collection_run_id=run.id,
    )
    assert res2.action == UpsertAction.UPDATED
    assert res2.tender_id == res1.tender_id

    with pytest.raises(TenderDomainError):
        service.upsert_collected_tender(
            payload_no_ref.model_copy(update={"category_id": uuid.uuid4()}),
            collection_run_id=run.id,
        )


def test_collection_run_service_prevents_concurrent_running_for_same_source(
    db: Session,
) -> None:
    service = CollectionRunService(db)
    running_run = service.start_run(source_name="tuneps")
    assert running_run.status == CollectionRunStatus.RUNNING

    with pytest.raises(CollectionRunAlreadyRunningError):
        service.start_run(source_name="tuneps")

    # Different source is allowed
    other_run = service.start_run(source_name="other_source")
    assert other_run.status == CollectionRunStatus.RUNNING

    # Once finished, starting again for the same source succeeds
    running_run.status = CollectionRunStatus.SUCCESS
    db.add(running_run)
    db.commit()

    next_run = service.start_run(source_name="tuneps")
    assert next_run.id != running_run.id
    assert next_run.status == CollectionRunStatus.RUNNING


def test_collection_runs_list_requires_admin_rbac(
    client: TestClient, db: Session
) -> None:
    run = _create_collection_run(db)

    assert client.get(f"{settings.API_V1_STR}/collection-runs/").status_code == 401
    assert (
        client.get(f"{settings.API_V1_STR}/collection-runs/{run.id}").status_code
        == 401
    )

    for role_name in (
        RoleName.COMMERCIAL_MANAGER,
        RoleName.TECHNICAL_MANAGER,
        RoleName.MANAGEMENT,
        RoleName.READ_ONLY,
    ):
        headers = _create_role_headers(client, db, role_name)
        assert (
            client.get(
                f"{settings.API_V1_STR}/collection-runs/", headers=headers
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"{settings.API_V1_STR}/collection-runs/{run.id}", headers=headers
            ).status_code
            == 403
        )

    admin_headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)
    r_admin = client.get(
        f"{settings.API_V1_STR}/collection-runs/", headers=admin_headers
    )
    assert r_admin.status_code == 200


def test_collection_runs_detail_not_found_returns_404(
    client: TestClient, db: Session
) -> None:
    run = _create_collection_run(db)
    admin_headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)

    r_ok = client.get(
        f"{settings.API_V1_STR}/collection-runs/{run.id}", headers=admin_headers
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["id"] == str(run.id)

    r_404 = client.get(
        f"{settings.API_V1_STR}/collection-runs/{uuid.uuid4()}",
        headers=admin_headers,
    )
    assert r_404.status_code == 404


def test_collection_runs_filters_source_name_and_status_and_pagination(
    client: TestClient, db: Session
) -> None:
    _create_collection_run(
        db, source_name="tuneps", status=CollectionRunStatus.SUCCESS
    )
    run_tuneps_blocked = _create_collection_run(
        db, source_name="tuneps", status=CollectionRunStatus.BLOCKED
    )
    _create_collection_run(
        db, source_name="other_source", status=CollectionRunStatus.BLOCKED
    )
    admin_headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)

    r_filtered = client.get(
        f"{settings.API_V1_STR}/collection-runs/",
        headers=admin_headers,
        params={
            "source_name": "tuneps",
            "status": CollectionRunStatus.BLOCKED.value,
            "page": 1,
            "page_size": 10,
        },
    )
    assert r_filtered.status_code == 200
    body = r_filtered.json()
    assert body["count"] == 1
    assert len(body["data"]) == 1
    assert body["data"][0]["id"] == str(run_tuneps_blocked.id)
    assert body["data"][0]["source_name"] == "tuneps"
    assert body["data"][0]["status"] == CollectionRunStatus.BLOCKED.value
