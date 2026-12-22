import json
import ssl
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, delete, select

from app import crud
from app.collectors.base import CollectorBlockedError
from app.collectors.tuneps import (
    TunepsClient,
    TunepsCollector,
    build_tuneps_ssl_context,
    normalize_tuneps_tender,
    parse_tuneps_datetime,
)
from app.collectors.tuneps.schemas import TunepsDetailPayload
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
from app.services.collection_run_service import CollectionRunService
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "tuneps"


@pytest.fixture(autouse=True)
def _cleanup_tuneps_test_data(db: Session) -> Generator[None]:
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


def _load_fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


def test_tuneps_tls_never_uses_verify_false() -> None:
    ctx = build_tuneps_ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True

    collectors_dir = Path(__file__).resolve().parents[2] / "app" / "collectors"
    for py_file in collectors_dir.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        assert "verify=False" not in content, f"Forbidden verify=False in {py_file}"
        assert "CERT_NONE" not in content, f"Forbidden CERT_NONE in {py_file}"


def test_tuneps_normalizer_dates_language_fallback_and_null_budget() -> None:
    # Africa/Tunis (UTC+1 in summer) -> UTC, including trailing " 000 000"
    dt = parse_tuneps_datetime("2020-07-19 10:56:00 000 000")
    assert dt == datetime(2020, 7, 19, 9, 56, tzinfo=UTC)

    detail_data = _load_fixture("tender_detail_1.json")["payload"]
    detail = TunepsDetailPayload.model_validate(detail_data)
    normalized = normalize_tuneps_tender(detail)
    assert normalized.reference_number == "20200700414"
    assert normalized.public_buyer == "Gouvernorat Kasserine"
    assert normalized.estimated_budget is None
    assert normalized.source_reference == "1"
    assert (
        normalized.source_url
        == f"{settings.TUNEPS_BASE_URL}/portail/offres/details/1/20200700414"
    )

    # Language fallback: Fr empty -> Ar -> En
    fallback_ar = normalize_tuneps_tender(
        detail.model_copy(update={"bidNmFr": "", "bidNmAr": "عنوان بالعربية", "bidNmEn": "English title"})
    )
    assert fallback_ar.title == "عنوان بالعربية"

    fallback_en = normalize_tuneps_tender(
        detail.model_copy(update={"bidNmFr": None, "bidNmAr": "  ", "bidNmEn": "English title"})
    )
    assert fallback_en.title == "English title"

    # Missing required field -> ValueError
    with pytest.raises(ValueError):
        normalize_tuneps_tender(detail.model_copy(update={"bidInstNm": ""}))


def test_tuneps_collector_create_idempotent_and_amendment_from_fixtures(
    db: Session,
) -> None:
    future_deadline = (datetime.now(UTC) + timedelta(days=20)).strftime(
        "%Y-%m-%d %H:%M:%S.0"
    )
    detail_json = _load_fixture("tender_detail_1.json")
    detail_json["payload"]["epBidMasterId"] = 990001
    detail_json["payload"]["bidNo"] = f"2026{uuid.uuid4().hex[:6]}"
    detail_json["payload"]["bdRecvEndDt"] = future_deadline

    list_json: dict[str, Any] = {
        "code": "200",
        "payload": {
            "total": 1,
            "data": [
                {
                    "epBidMasterId": 990001,
                    "bidNo": detail_json["payload"]["bidNo"],
                    "bidInstNm": detail_json["payload"]["bidInstNm"],
                    "bidNmFr": detail_json["payload"]["bidNmFr"],
                    "publicDt": detail_json["payload"]["publicDt"],
                    "bdRecvEndDt": future_deadline,
                }
            ],
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api2/portail/bid/master/data":
            return httpx.Response(200, json=list_json)
        if request.url.path == "/api2/portail/bid/master/990001":
            return httpx.Response(200, json=detail_json)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    client = TunepsClient(
        transport=transport, rate_limit_seconds=0.0, sleep_fn=lambda _: None
    )
    from app.models import SearchProfile

    unfiltered_profile = SearchProfile(
        name=f"Unfiltered-{uuid.uuid4().hex[:6]}",
        is_active=True,
        is_default=False,
        open_only=True,
    )
    db.add(unfiltered_profile)
    db.commit()
    db.refresh(unfiltered_profile)

    collector = TunepsCollector(db, client=client)

    run1 = collector.collect(search_profile_id=unfiltered_profile.id)
    assert run1.status == CollectionRunStatus.SUCCESS
    assert run1.tenders_found == 1
    assert run1.tenders_created == 1
    assert run1.tenders_updated == 0
    assert run1.tenders_skipped == 0

    tender = db.exec(
        select(Tender).where(Tender.source_reference == "990001")
    ).first()
    assert tender is not None
    assert tender.source_name == "tuneps"
    assert tender.is_demo is False
    assert tender.estimated_budget is None

    # Second run with identical payload -> SKIPPED
    run2 = collector.collect(search_profile_id=unfiltered_profile.id)
    assert run2.status == CollectionRunStatus.SUCCESS
    assert run2.tenders_skipped == 1
    assert run2.tenders_created == 0

    # Third run with extended deadline -> AMENDED
    new_deadline = (datetime.now(UTC) + timedelta(days=30)).strftime(
        "%Y-%m-%d %H:%M:%S.0"
    )
    list_json["payload"]["data"][0]["bdRecvEndDt"] = new_deadline
    detail_json["payload"]["bdRecvEndDt"] = new_deadline

    run3 = collector.collect(search_profile_id=unfiltered_profile.id)
    assert run3.status == CollectionRunStatus.SUCCESS
    assert run3.tenders_updated == 1
    db.refresh(tender)
    assert tender.status == TenderStatus.AMENDED


@pytest.mark.parametrize("blocked_status", [403, 429])
def test_tuneps_client_blocks_immediately_on_403_429_no_retry(
    db: Session, blocked_status: int
) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(blocked_status, text="Access Denied")

    client = TunepsClient(
        transport=httpx.MockTransport(handler),
        rate_limit_seconds=0.0,
        sleep_fn=lambda _: None,
    )
    run = TunepsCollector(db, client=client).collect()
    assert calls == 1
    assert run.status == CollectionRunStatus.BLOCKED
    assert run.finished_at is not None


def test_tuneps_client_blocks_on_captcha_and_never_retries(db: Session) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html><div class='g-recaptcha'></div></html>",
        )

    client = TunepsClient(
        transport=httpx.MockTransport(handler),
        rate_limit_seconds=0.0,
        sleep_fn=lambda _: None,
    )
    with pytest.raises(CollectorBlockedError):
        client.search_tenders()
    assert calls == 1

    calls = 0
    run = TunepsCollector(db, client=client).collect()
    assert calls == 1
    assert run.status == CollectionRunStatus.BLOCKED


def test_tuneps_client_retries_5xx_and_fails_on_invalid_json(db: Session) -> None:
    calls = 0

    def handler_500(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503, text="Service Unavailable")

    client_500 = TunepsClient(
        transport=httpx.MockTransport(handler_500),
        rate_limit_seconds=0.0,
        sleep_fn=lambda _: None,
        backoff_base_seconds=0.0,
    )
    run_500 = TunepsCollector(db, client=client_500).collect()
    assert calls == 3  # 1 initial + 2 retries
    assert run_500.status == CollectionRunStatus.FAILED

    def handler_bad_json(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"code": "200", "unexpected": "shape"})

    client_bad = TunepsClient(
        transport=httpx.MockTransport(handler_bad_json),
        rate_limit_seconds=0.0,
        sleep_fn=lambda _: None,
    )
    run_bad = TunepsCollector(db, client=client_bad).collect()
    assert run_bad.status == CollectionRunStatus.FAILED


def test_tuneps_collector_finalizes_after_exception_and_expires_stale_run(
    db: Session,
) -> None:
    stale = CollectionRun(
        source_name="tuneps",
        status=CollectionRunStatus.RUNNING,
        started_at=datetime.now(UTC) - timedelta(minutes=35),
    )
    db.add(stale)
    db.commit()

    # Stale >30 min run is expired automatically by start_run
    def boom_handler(_request: httpx.Request) -> httpx.Response:
        raise ValueError("Simulated unexpected crash")

    client = TunepsClient(
        transport=httpx.MockTransport(boom_handler),
        rate_limit_seconds=0.0,
        sleep_fn=lambda _: None,
    )
    run = TunepsCollector(db, client=client).collect()
    db.refresh(stale)
    assert stale.status == CollectionRunStatus.FAILED
    assert run.status == CollectionRunStatus.FAILED
    assert run.finished_at is not None


def test_collector_endpoints_disabled_403_lock_409_rbac_and_status(
    client: TestClient, db: Session
) -> None:
    # Unauthenticated -> 401
    assert (
        client.post(f"{settings.API_V1_STR}/collection-runs/tuneps").status_code == 401
    )
    assert client.get(f"{settings.API_V1_STR}/collector/status").status_code == 401

    # Disabled by default -> 403 even for administrator
    admin_headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)
    with patch.object(settings, "TUNEPS_COLLECTOR_ENABLED", False):
        r_disabled = client.post(
            f"{settings.API_V1_STR}/collection-runs/tuneps",
            headers=admin_headers,
        )
        assert r_disabled.status_code == 403

    # Non-allowed roles -> 403
    for role_name in (
        RoleName.TECHNICAL_MANAGER,
        RoleName.MANAGEMENT,
        RoleName.READ_ONLY,
    ):
        headers = _create_role_headers(client, db, role_name)
        with patch.object(settings, "TUNEPS_COLLECTOR_ENABLED", True):
            assert (
                client.post(
                    f"{settings.API_V1_STR}/collection-runs/tuneps",
                    headers=headers,
                ).status_code
                == 403
            )

    # Lock -> 409 when a tuneps run is already running
    CollectionRunService(db).start_run(source_name="tuneps")
    with patch.object(settings, "TUNEPS_COLLECTOR_ENABLED", True):
        r_lock = client.post(
            f"{settings.API_V1_STR}/collection-runs/tuneps",
            headers=admin_headers,
        )
        assert r_lock.status_code == 409

    # GET /collector/status
    r_status = client.get(
        f"{settings.API_V1_STR}/collector/status", headers=admin_headers
    )
    assert r_status.status_code == 200
    status_body = r_status.json()
    assert status_body["is_running"] is True
    assert status_body["is_blocked"] is False
    assert len(status_body["recent_runs"]) == 1


def test_collection_run_tenders_endpoint_rbac_pagination_and_source_filter(
    client: TestClient, db: Session
) -> None:
    from app.models import TenderStatus
    from app.schemas.tender import CollectedTenderPayload
    from app.services.tender_service import TenderService

    unknown_run_id = uuid.uuid4()
    # Unauthenticated -> 401
    assert (
        client.get(
            f"{settings.API_V1_STR}/collection-runs/{unknown_run_id}/tenders"
        ).status_code
        == 401
    )

    admin_headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)
    commercial_headers = _create_role_headers(
        client, db, RoleName.COMMERCIAL_MANAGER
    )

    # Non-allowed roles -> 403
    for role_name in (
        RoleName.TECHNICAL_MANAGER,
        RoleName.MANAGEMENT,
        RoleName.READ_ONLY,
    ):
        headers = _create_role_headers(client, db, role_name)
        assert (
            client.get(
                f"{settings.API_V1_STR}/collection-runs/{unknown_run_id}/tenders",
                headers=headers,
            ).status_code
            == 403
        )

    # Unknown run -> 404
    assert (
        client.get(
            f"{settings.API_V1_STR}/collection-runs/{unknown_run_id}/tenders",
            headers=admin_headers,
        ).status_code
        == 404
    )

    run_service = CollectionRunService(db)
    tender_service = TenderService(db)

    def _mark_success(run: CollectionRun) -> None:
        run.status = CollectionRunStatus.SUCCESS
        run.finished_at = datetime.now(UTC)
        db.add(run)
        db.commit()

    # Empty run -> 200 with count=0
    empty_run = run_service.start_run(source_name="tuneps")
    _mark_success(empty_run)
    r_empty = client.get(
        f"{settings.API_V1_STR}/collection-runs/{empty_run.id}/tenders",
        headers=commercial_headers,
    )
    assert r_empty.status_code == 200
    assert r_empty.json()["count"] == 0
    assert r_empty.json()["data"] == []

    # Seed one pre-existing TUNEPS tender in run_1, then update multiple fields in run_2 + create a new one
    run_1 = run_service.start_run(source_name="tuneps")
    ref_existing = f"2026{uuid.uuid4().hex[:6]}"
    ref_created = f"2026{uuid.uuid4().hex[:6]}"
    tender_service.upsert_collected_tender(
        CollectedTenderPayload(
            title="Ancien titre TUNEPS",
            reference_number=ref_existing,
            public_buyer="Ministère Test",
            source_name="tuneps",
            source_reference=f"src-{ref_existing}",
            source_url=f"https://www.tuneps.tn/portail/offres/details/1/{ref_existing}",
            status=TenderStatus.NEW,
        ),
        collection_run_id=run_1.id,
        source_name="tuneps",
    )
    _mark_success(run_1)

    run_2 = run_service.start_run(source_name="tuneps")
    # Update existing tender (multiple fields -> deduplicated in response as "updated")
    tender_service.upsert_collected_tender(
        CollectedTenderPayload(
            title="Titre modifié TUNEPS",
            reference_number=ref_existing,
            public_buyer="Ministère Test",
            location="Tunis",
            source_name="tuneps",
            source_reference=f"src-{ref_existing}",
            source_url=f"https://www.tuneps.tn/portail/offres/details/1/{ref_existing}",
            status=TenderStatus.NEW,
        ),
        collection_run_id=run_2.id,
        source_name="tuneps",
    )
    # Create second tender in run_2 ("created")
    tender_service.upsert_collected_tender(
        CollectedTenderPayload(
            title="Nouvelle annonce TUNEPS",
            reference_number=ref_created,
            public_buyer="ONAS",
            source_name="tuneps",
            source_reference=f"src-{ref_created}",
            source_url=f"https://www.tuneps.tn/portail/offres/details/2/{ref_created}",
            status=TenderStatus.NEW,
        ),
        collection_run_id=run_2.id,
        source_name="tuneps",
    )
    _mark_success(run_2)

    # Pagination page=1, page_size=1
    r_p1 = client.get(
        f"{settings.API_V1_STR}/collection-runs/{run_2.id}/tenders?page=1&page_size=1",
        headers=commercial_headers,
    )
    assert r_p1.status_code == 200
    body_p1 = r_p1.json()
    assert body_p1["count"] == 2
    assert len(body_p1["data"]) == 1

    # Page 2
    r_p2 = client.get(
        f"{settings.API_V1_STR}/collection-runs/{run_2.id}/tenders?page=2&page_size=1",
        headers=admin_headers,
    )
    assert r_p2.status_code == 200
    body_p2 = r_p2.json()
    assert body_p2["count"] == 2
    assert len(body_p2["data"]) == 1

    all_items = body_p1["data"] + body_p2["data"]
    by_ref = {item["reference_number"]: item for item in all_items}
    assert by_ref[ref_existing]["change_type"] == "updated"
    assert by_ref[ref_created]["change_type"] == "created"

    # GET /tenders?source_name=tuneps vs nonexistent source
    r_tuneps = client.get(
        f"{settings.API_V1_STR}/tenders/?source_name=tuneps&search={ref_created}",
        headers=admin_headers,
    )
    assert r_tuneps.status_code == 200
    assert r_tuneps.json()["count"] == 1
    assert r_tuneps.json()["data"][0]["reference_number"] == ref_created

    r_other_source = client.get(
        f"{settings.API_V1_STR}/tenders/?source_name=manual&search={ref_created}",
        headers=admin_headers,
    )
    assert r_other_source.status_code == 200
    assert r_other_source.json()["count"] == 0
