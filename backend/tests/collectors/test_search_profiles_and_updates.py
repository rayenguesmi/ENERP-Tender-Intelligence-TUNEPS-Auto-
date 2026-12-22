import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlmodel import Session, select

from app import crud
from app.collectors.tuneps.client import TunepsClient
from app.collectors.tuneps.collector import TunepsCollector
from app.core.config import settings
from app.models import (
    CollectionRun,
    CollectionRunStatus,
    Role,
    RoleName,
    SearchProfile,
    Tender,
    TenderStatus,
    TenderUpdate,
    UserCreate,
)
from app.schemas.search_profile import SearchProfileCreate
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "tuneps"


def _load_fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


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


def test_search_profile_keyword_validation_normalization_and_default_seed(
    db: Session,
) -> None:
    # Default ENERP profile seeded by init_db
    default_profile = db.exec(
        select(SearchProfile).where(SearchProfile.is_default.is_(True))  # type: ignore[attr-defined]
    ).first()
    assert default_profile is not None
    assert default_profile.name == "ENERP"
    assert "solaire" in default_profile.keywords_fr
    assert "à valider par ENERP" in (default_profile.notes or "")

    # Normalization: accents & case stripped, duplicates removed
    created = SearchProfileCreate(
        name="  Énergie   Solaire  ",
        keywords_fr=["Photovoltaïque", "photovoltaique", "  Énergie   Solaire "],
        keywords_ar=["طَاقَةٌ شَمْسِيَّةٌ", "طاقة شمسية"],
        keywords_en=["Solar Panel", "SOLAR panel"],
    )
    assert created.name == "Énergie Solaire"
    assert created.keywords_fr == ["photovoltaique", "energie solaire"]
    assert created.keywords_ar == ["طاقة شمسية"]
    assert created.keywords_en == ["solar panel"]

    # Max 50 keywords enforced
    with pytest.raises(ValidationError):
        SearchProfileCreate(
            name="TooMany",
            keywords_fr=[f"kw{i}" for i in range(51)],
        )

    # Max keyword length enforced
    with pytest.raises(ValidationError):
        SearchProfileCreate(
            name="TooLong",
            keywords_fr=["x" * 81],
        )


def test_search_profiles_rbac_single_default_and_trigger_404_dry_run(
    client: TestClient, db: Session
) -> None:
    # Unauthenticated -> 401
    assert client.get(f"{settings.API_V1_STR}/search-profiles/").status_code == 401
    assert (
        client.post(
            f"{settings.API_V1_STR}/search-profiles/",
            json={"name": "Unauth"},
        ).status_code
        == 401
    )

    # Non-allowed role -> 403 on write, 200 on read
    tech_headers = _create_role_headers(client, db, RoleName.TECHNICAL_MANAGER)
    assert (
        client.get(
            f"{settings.API_V1_STR}/search-profiles/", headers=tech_headers
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"{settings.API_V1_STR}/search-profiles/",
            headers=tech_headers,
            json={"name": "ForbiddenProfile"},
        ).status_code
        == 403
    )

    # Commercial manager can create/update a default profile (single default enforced)
    cm_headers = _create_role_headers(client, db, RoleName.COMMERCIAL_MANAGER)
    p1_name = f"TestProf-{uuid.uuid4().hex[:6]}"
    r_create = client.post(
        f"{settings.API_V1_STR}/search-profiles/",
        headers=cm_headers,
        json={
            "name": p1_name,
            "keywords_fr": ["Solaire"],
            "is_default": True,
        },
    )
    assert r_create.status_code == 201
    p1_id = r_create.json()["id"]

    defaults = db.exec(
        select(SearchProfile).where(SearchProfile.is_default.is_(True))  # type: ignore[attr-defined]
    ).all()
    assert len(defaults) == 1
    assert str(defaults[0].id) == p1_id

    # Unknown search_profile_id on trigger -> 404
    with patch.object(settings, "TUNEPS_COLLECTOR_ENABLED", True):
        r_404 = client.post(
            f"{settings.API_V1_STR}/collection-runs/tuneps?search_profile_id={uuid.uuid4()}",
            headers=cm_headers,
        )
        assert r_404.status_code == 404

    # Restore ENERP as default so subsequent tests see clean default
    enerp = db.exec(select(SearchProfile).where(SearchProfile.name == "ENERP")).first()
    assert enerp is not None
    client.patch(
        f"{settings.API_V1_STR}/search-profiles/{enerp.id}",
        headers=cm_headers,
        json={"is_default": True},
    )


def test_collector_non_descending_public_dt_fails_without_fallback(
    db: Session,
) -> None:
    bad_list: dict[str, Any] = {
        "code": "200",
        "payload": {
            "total": 2,
            "data": [
                {
                    "epBidMasterId": 880001,
                    "bidNo": "2026880001",
                    "bidInstNm": "STEG",
                    "bidNmFr": "Ancien",
                    "publicDt": "2026-12-01 09:00:00.0",
                    "bdRecvEndDt": "2027-01-10 10:00:00.0",
                    "publicYn": "Y",
                },
                {
                    "epBidMasterId": 880002,
                    "bidNo": "2026880002",
                    "bidInstNm": "STEG",
                    "bidNmFr": "Plus récent mais mal trié",
                    "publicDt": "2026-12-10 09:00:00.0",
                    "bdRecvEndDt": "2027-01-10 10:00:00.0",
                    "publicYn": "Y",
                },
            ],
        },
    }

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=bad_list)

    client = TunepsClient(
        transport=httpx.MockTransport(handler),
        rate_limit_seconds=0.0,
        sleep_fn=lambda _: None,
    )
    run = TunepsCollector(db, client=client).collect()
    assert run.status == CollectionRunStatus.FAILED
    assert "publicDt non décroissant" in (run.error_message or "")


def test_collector_filters_multikeyword_dedup_app_filter_and_dry_run(
    db: Session,
) -> None:
    future_dl = (datetime.now(UTC) + timedelta(days=25)).strftime("%Y-%m-%d %H:%M:%S.0")
    profile = SearchProfile(
        name=f"FilterTest-{uuid.uuid4().hex[:6]}",
        is_active=True,
        is_default=False,
        keywords_fr=["solaire", "pompage"],
        buyers_exclude=["sonede"],
        locations=["tunis"],
        open_only=True,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)

    detail_base = _load_fixture("tender_detail_1.json")["payload"]
    d_match = {
        **detail_base,
        "epBidMasterId": 910001,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Centrale solaire photovoltaique",
        "bidInstNm": "ANME",
        "executionPlaceStrFr": "TUNIS",
        "publicDt": "2026-12-12 10:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    d_excluded_buyer = {
        **detail_base,
        "epBidMasterId": 910002,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Pompage solaire",
        "bidInstNm": "SONEDE",
        "executionPlaceStrFr": "TUNIS",
        "publicDt": "2026-12-11 10:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    d_wrong_loc = {
        **detail_base,
        "epBidMasterId": 910003,
        "bidNo": f"2026{uuid.uuid4().hex[:6]}",
        "bidNmFr": "Station de pompage",
        "bidInstNm": "CRDA",
        "executionPlaceStrFr": "SFAX",
        "publicDt": "2026-12-10 10:00:00.0",
        "bdRecvEndDt": future_dl,
    }
    details_map = {910001: d_match, 910002: d_excluded_buyer, 910003: d_wrong_loc}
    seen_bodies: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/bid/master/data"):
            body = json.loads(req.content.decode("utf-8"))
            seen_bodies.append(body)
            kws = [c["value"] for c in body.get("dataSearch", []) if c["key"] == "bidNmFr"]
            if kws == ["SOLAIRE"]:
                rows = [d_match, d_excluded_buyer]
            else:
                # pompage returns d_excluded_buyer again (tests deduplication) + d_wrong_loc
                rows = [d_excluded_buyer, d_wrong_loc]
            return httpx.Response(
                200,
                json={
                    "code": "200",
                    "payload": {"total": len(rows), "data": rows},
                },
            )
        eid = int(req.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, json={"code": "200", "payload": details_map[eid]})

    # 1) dry_run writes nothing to DB
    runs_before = len(db.exec(select(CollectionRun)).all())
    tenders_before = len(db.exec(select(Tender)).all())

    client = TunepsClient(
        transport=httpx.MockTransport(handler),
        rate_limit_seconds=0.0,
        sleep_fn=lambda _: None,
    )
    dry_res = TunepsCollector(db, client=client).collect(
        search_profile_id=profile.id, dry_run=True
    )
    assert dry_res.details["dry_run"] is True
    assert dry_res.tenders_found == 1  # only d_match passes buyers_exclude & locations
    assert len(db.exec(select(CollectionRun)).all()) == runs_before
    assert len(db.exec(select(Tender)).all()) == tenders_before

    # Verify API sort & dataSearch structure
    assert "sort" in seen_bodies[0]
    assert seen_bodies[0]["sort"]["nameCol"] == "publicDt"
    keys = {c["key"] for c in seen_bodies[0]["dataSearch"]}
    assert {"publicYn", "bidNmFr", "bdRecvEndDt"}.issubset(keys)

    # 2) Real run persists only d_match, rejects d_excluded_buyer & d_wrong_loc, deduplicates
    real_run = TunepsCollector(db, client=client).collect(search_profile_id=profile.id)
    assert real_run.status == CollectionRunStatus.SUCCESS
    assert real_run.tenders_found == 1
    assert real_run.tenders_created == 1
    assert real_run.details["filtered_out"] == 2
    assert real_run.details["deduplicated_hits"] == 1
    assert real_run.details["profile_id"] == str(profile.id)
    assert db.exec(select(Tender).where(Tender.source_reference == "910002")).first() is None
    assert db.exec(select(Tender).where(Tender.source_reference == "910003")).first() is None


def test_tracked_tenders_refresh_deadline_extended_amended_and_protected(
    db: Session,
) -> None:
    now = datetime.now(UTC)
    dl_initial = (now + timedelta(days=15)).replace(microsecond=0)
    dl_extended = (now + timedelta(days=30)).replace(microsecond=0)

    # Seed two tracked tenders (UNDER_REVIEW and QUALIFIED) + one DISAPPEARED tender
    t_tracked = Tender(
        title="Ancien titre suivi",
        reference_number=f"2026{uuid.uuid4().hex[:6]}",
        public_buyer="STEG",
        submission_deadline=dl_initial,
        source_name="tuneps",
        source_reference="920001",
        dedup_fingerprint=uuid.uuid4().hex,
        status=TenderStatus.UNDER_REVIEW,
        technical_notes="Note technique protégée",
    )
    t_disappeared = Tender(
        title="Annonce disparue de la liste ouverte",
        reference_number=f"2026{uuid.uuid4().hex[:6]}",
        public_buyer="ONAS",
        submission_deadline=dl_initial,
        source_name="tuneps",
        source_reference="920099",
        dedup_fingerprint=uuid.uuid4().hex,
        status=TenderStatus.NEW,
    )
    # Seed a second tracked tender to verify TUNEPS_REFRESH_TRACKED_MAX=1 cap
    t_tracked_extra = Tender(
        title="Deuxième suivi",
        reference_number=f"2026{uuid.uuid4().hex[:6]}",
        public_buyer="SONEDE",
        submission_deadline=dl_initial,
        source_name="tuneps",
        source_reference="920002",
        dedup_fingerprint=uuid.uuid4().hex,
        status=TenderStatus.QUALIFIED,
        last_collected_at=now,
    )
    db.add(t_tracked)
    db.add(t_disappeared)
    db.add(t_tracked_extra)
    db.commit()
    db.refresh(t_tracked)
    db.refresh(t_disappeared)

    detail_base = _load_fixture("tender_detail_1.json")["payload"]
    updated_tracked_detail = {
        **detail_base,
        "epBidMasterId": 920001,
        "bidNo": t_tracked.reference_number,
        "bidNmFr": "Nouveau titre modifié suivi",
        "bidInstNm": "STEG",
        "bdRecvEndDt": (dl_extended + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S.0"),
        "publicYn": "Y",
        "cancelYn": "Y",  # unconfirmed field -> must be ignored
    }

    sleep_calls: list[float] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/bid/master/data"):
            # Empty open list -> discovery stops immediately, tracked refresh MUST still run!
            return httpx.Response(200, json={"code": "200", "payload": {"total": 0, "data": []}})
        eid = int(req.url.path.rsplit("/", 1)[-1])
        assert eid == 920001  # capped at refresh_tracked_max=1 (oldest last_collected_at first)
        return httpx.Response(
            200, json={"code": "200", "payload": updated_tracked_detail}
        )

    client = TunepsClient(
        transport=httpx.MockTransport(handler),
        rate_limit_seconds=0.1,
        sleep_fn=lambda s: sleep_calls.append(s),
    )
    run = TunepsCollector(
        db,
        client=client,
        stop_after_unchanged=1,
        refresh_tracked_max=1,
        max_requests_per_run=10,
    ).collect()

    assert run.status == CollectionRunStatus.SUCCESS
    assert run.details["tracked_refreshed"] == 1
    assert len(run.details["deadline_changes"]) == 1
    assert run.details["deadline_changes"][0]["reference_number"] == t_tracked.reference_number

    db.refresh(t_tracked)
    assert t_tracked.status == TenderStatus.UNDER_REVIEW  # protected!
    assert t_tracked.technical_notes == "Note technique protégée"  # protected!
    assert t_tracked.last_collected_at is not None

    updates = db.exec(
        select(TenderUpdate).where(TenderUpdate.collection_run_id == run.id)
    ).all()
    change_types = {u.change_type for u in updates}
    assert "deadline_extended" in change_types
    assert "amended" in change_types

    # Disappeared tender is NEVER deleted or marked cancelled
    db.refresh(t_disappeared)
    assert t_disappeared.status == TenderStatus.NEW
    assert len(sleep_calls) >= 1
