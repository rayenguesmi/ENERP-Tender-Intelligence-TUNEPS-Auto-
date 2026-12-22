import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import crud
from app.collectors.tuneps.client import TunepsClient
from app.collectors.tuneps.collector import (
    TunepsCollector,
    get_profile_watermark,
)
from app.core.config import settings
from app.models import (
    CollectionRunStatus,
    Role,
    RoleName,
    SearchProfile,
    Tender,
    UserCreate,
)
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "tuneps"


def _load_detail_base() -> dict[str, Any]:
    return json.loads(
        (FIXTURES_DIR / "tender_detail_1.json").read_text(encoding="utf-8")
    )["payload"]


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


def test_incremental_initial_run_subsequent_overlap_and_zero_new(
    db: Session,
) -> None:
    profile = SearchProfile(
        name=f"IncProf-{uuid.uuid4().hex[:6]}",
        is_active=True,
        is_default=False,
        open_only=True,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)

    base = _load_detail_base()
    future_dl = (datetime.now(UTC) + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S.0")
    t1 = {
        **base,
        "epBidMasterId": 950001,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Avis initial 1",
        "bidInstNm": "ANME",
        "publicDt": "2026-12-10 10:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    t2 = {
        **base,
        "epBidMasterId": 950002,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Avis initial 2",
        "bidInstNm": "ANME",
        "publicDt": "2026-12-09 10:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    t3_new = {
        **base,
        "epBidMasterId": 950003,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Nouvel avis 3",
        "bidInstNm": "ANME",
        "publicDt": "2026-12-12 12:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    t4_new = {
        **base,
        "epBidMasterId": 950004,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Nouvel avis 4",
        "bidInstNm": "ANME",
        "publicDt": "2026-12-12 11:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    t_old = {
        **base,
        "epBidMasterId": 950000,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Avis très ancien",
        "bidInstNm": "ANME",
        "publicDt": "2026-12-01 08:00:00.0",
        "bdRecvEndDt": future_dl,
    }

    details = {
        950000: t_old,
        950001: t1,
        950002: t2,
        950003: t3_new,
        950004: t4_new,
    }
    list_rows = [t1, t2]
    captured_bodies: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/bid/master/data"):
            captured_bodies.append(json.loads(req.content.decode("utf-8")))
            return httpx.Response(
                200,
                json={
                    "code": "200",
                    "payload": {"total": len(list_rows), "data": list_rows},
                },
            )
        eid = int(req.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, json={"code": "200", "payload": details[eid]})

    client = TunepsClient(
        transport=httpx.MockTransport(handler),
        rate_limit_seconds=0.0,
        sleep_fn=lambda _: None,
    )

    # 1) Initial run: capped by max_tenders_per_run=1 -> only t1 collected, watermark=2026-12-10T09:00Z
    run1 = TunepsCollector(
        db, client=client, max_tenders_per_run=1, watermark_overlap_hours=24
    ).collect(search_profile_id=profile.id)
    assert run1.status == CollectionRunStatus.SUCCESS
    assert run1.details["is_initial_run"] is True
    assert run1.tenders_created == 1
    assert run1.details["new_since_last_run"] == [t1["bidNo"]]
    wm1 = get_profile_watermark(db, profile.id)
    assert wm1 == datetime(2026, 12, 10, 9, 0, tzinfo=UTC)

    # 2) Subsequent run: t3_new, t4_new (new), t1 (overlap -> skipped, no duplicate), t_old (< threshold -> stops!)
    # Notice max_tenders_per_run=1 is IGNORED on subsequent runs -> both t3_new and t4_new are created!
    list_rows = [t3_new, t4_new, t1, t_old]
    run2 = TunepsCollector(
        db, client=client, max_tenders_per_run=1, watermark_overlap_hours=24
    ).collect(search_profile_id=profile.id)
    assert run2.status == CollectionRunStatus.SUCCESS
    assert run2.details["is_initial_run"] is False
    assert run2.tenders_created == 2
    assert run2.tenders_skipped == 1
    assert set(run2.details["new_since_last_run"]) == {t3_new["bidNo"], t4_new["bidNo"]}
    # Verify API publicDt filter was sent (2026-12-10 - 24h = 2026-12-09)
    pub_filters = [
        c for c in captured_bodies[-1]["dataSearch"] if c["key"] == "publicDt"
    ]
    assert pub_filters and pub_filters[0]["specificSearch"] == ">="
    assert pub_filters[0]["value"] == "2026-12-09"
    # Verify t_old was never fetched via detail
    assert db.exec(select(Tender).where(Tender.source_reference == "950000")).first() is None
    # Verify watermark advanced to t3_new publicDt (2026-12-12T11:00Z)
    wm2 = get_profile_watermark(db, profile.id)
    assert wm2 == datetime(2026, 12, 12, 11, 0, tzinfo=UTC)

    # 3) Third run with no new tenders -> created=0, status=SUCCESS
    list_rows = [t3_new]
    run3 = TunepsCollector(db, client=client, watermark_overlap_hours=24).collect(
        search_profile_id=profile.id
    )
    assert run3.status == CollectionRunStatus.SUCCESS
    assert run3.tenders_created == 0
    assert run3.details["new_since_last_run"] == []


def test_request_cap_partial_and_failed_do_not_advance_watermark(
    db: Session,
) -> None:
    profile = SearchProfile(
        name=f"CapProf-{uuid.uuid4().hex[:6]}",
        is_active=True,
        is_default=False,
        open_only=True,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)

    base = _load_detail_base()
    future_dl = (datetime.now(UTC) + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S.0")
    t_init = {
        **base,
        "epBidMasterId": 960001,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Init item",
        "bidInstNm": "STEG",
        "publicDt": "2026-12-10 10:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    t_newer_1 = {
        **base,
        "epBidMasterId": 960002,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Newer 1",
        "bidInstNm": "STEG",
        "publicDt": "2026-12-13 10:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    t_newer_2 = {
        **base,
        "epBidMasterId": 960003,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Newer 2",
        "bidInstNm": "STEG",
        "publicDt": "2026-12-13 09:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    details = {960001: t_init, 960002: t_newer_1, 960003: t_newer_2}
    rows = [t_init]
    fail_mode = False

    def handler(req: httpx.Request) -> httpx.Response:
        if fail_mode:
            return httpx.Response(200, json={"bad": "json"})
        if req.url.path.endswith("/bid/master/data"):
            return httpx.Response(
                200, json={"code": "200", "payload": {"total": len(rows), "data": rows}}
            )
        eid = int(req.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, json={"code": "200", "payload": details[eid]})

    client = TunepsClient(
        transport=httpx.MockTransport(handler),
        rate_limit_seconds=0.0,
        sleep_fn=lambda _: None,
    )

    # Seed initial watermark
    TunepsCollector(db, client=client).collect(search_profile_id=profile.id)
    wm_initial = get_profile_watermark(db, profile.id)
    assert wm_initial == datetime(2026, 12, 10, 9, 0, tzinfo=UTC)

    # Hit max_requests_per_run=2 (1 list + 1 detail, before processing t_newer_2) -> PARTIAL, watermark unchanged
    rows = [t_newer_1, t_newer_2]
    partial_run = TunepsCollector(
        db, client=client, max_requests_per_run=2, page_size=20
    ).collect(search_profile_id=profile.id)
    assert partial_run.status == CollectionRunStatus.PARTIAL
    assert partial_run.details["reached_watermark"] is False
    assert "relancez" in (partial_run.error_message or "").lower()
    assert get_profile_watermark(db, profile.id) == wm_initial

    # FAILED run -> watermark unchanged
    fail_mode = True
    failed_run = TunepsCollector(db, client=client).collect(search_profile_id=profile.id)
    assert failed_run.status == CollectionRunStatus.FAILED
    assert get_profile_watermark(db, profile.id) == wm_initial


def test_watermark_per_profile_and_admin_reset_endpoint(
    client: TestClient, db: Session
) -> None:
    prof_a = SearchProfile(
        name=f"ProfA-{uuid.uuid4().hex[:6]}", is_active=True, is_default=False
    )
    prof_b = SearchProfile(
        name=f"ProfB-{uuid.uuid4().hex[:6]}", is_active=True, is_default=False
    )
    db.add(prof_a)
    db.add(prof_b)
    db.commit()
    db.refresh(prof_a)
    db.refresh(prof_b)

    base = _load_detail_base()
    future_dl = (datetime.now(UTC) + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S.0")
    t_a = {
        **base,
        "epBidMasterId": 970001,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Avis A",
        "bidInstNm": "ANME",
        "publicDt": "2026-12-11 10:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    t_b = {
        **base,
        "epBidMasterId": 970002,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Avis B",
        "bidInstNm": "ANME",
        "publicDt": "2026-12-14 10:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    current_row = t_a

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/bid/master/data"):
            return httpx.Response(
                200,
                json={"code": "200", "payload": {"total": 1, "data": [current_row]}},
            )
        return httpx.Response(200, json={"code": "200", "payload": current_row})

    tuneps_client = TunepsClient(
        transport=httpx.MockTransport(handler),
        rate_limit_seconds=0.0,
        sleep_fn=lambda _: None,
    )
    TunepsCollector(db, client=tuneps_client).collect(search_profile_id=prof_a.id)
    current_row = t_b
    TunepsCollector(db, client=tuneps_client).collect(search_profile_id=prof_b.id)

    assert get_profile_watermark(db, prof_a.id) == datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
    assert get_profile_watermark(db, prof_b.id) == datetime(2026, 12, 14, 9, 0, tzinfo=UTC)

    # RBAC on reset endpoint: 401 unauthenticated, 403 commercial_manager, 200 admin
    assert (
        client.post(
            f"{settings.API_V1_STR}/collector/watermark/reset?search_profile_id={prof_a.id}"
        ).status_code
        == 401
    )
    cm_headers = _create_role_headers(client, db, RoleName.COMMERCIAL_MANAGER)
    assert (
        client.post(
            f"{settings.API_V1_STR}/collector/watermark/reset?search_profile_id={prof_a.id}",
            headers=cm_headers,
        ).status_code
        == 403
    )

    admin_headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)
    r_reset = client.post(
        f"{settings.API_V1_STR}/collector/watermark/reset?search_profile_id={prof_a.id}",
        headers=admin_headers,
    )
    assert r_reset.status_code == 200

    # Profile A watermark is cleared, Profile B watermark is untouched
    r_status_a = client.get(
        f"{settings.API_V1_STR}/collector/status?search_profile_id={prof_a.id}",
        headers=admin_headers,
    )
    assert r_status_a.status_code == 200
    assert r_status_a.json()["watermark"] is None

    r_status_b = client.get(
        f"{settings.API_V1_STR}/collector/status?search_profile_id={prof_b.id}",
        headers=admin_headers,
    )
    assert r_status_b.status_code == 200
    assert r_status_b.json()["watermark"] is not None
