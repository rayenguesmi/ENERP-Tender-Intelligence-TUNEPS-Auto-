import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.collectors.base import CollectorBlockedError
from app.collectors.tuneps.collector import TunepsCollector, get_profile_watermark
from app.collectors.tuneps.normalizer import normalize_tuneps_consultation
from app.collectors.tuneps.schemas import (
    TunepsConsultationDetailResponse,
    TunepsConsultationListResponse,
    TunepsDetailResponse,
    TunepsListResponse,
)
from app.core.config import settings
from app.models import CollectionRunStatus, NoticeType, Tender
from app.services.tender_service import TenderService

FIXTURES_DIR = (
    Path(__file__).resolve().parents[1] / "fixtures" / "tuneps" / "consultations"
)
TENDER_FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "tuneps"


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


class _FakeAllClient:
    def __init__(self, *, block_tenders: bool = False, fail_tenders: bool = False):
        self.block_tenders = block_tenders
        self.fail_tenders = fail_tenders
        self.calls: list[str] = []

    def search_tenders(self, **_kwargs: Any) -> TunepsListResponse:
        self.calls.append("search_tenders")
        if self.block_tenders:
            raise CollectorBlockedError("HTTP 403 on tenders")
        if self.fail_tenders:
            raise RuntimeError("Simulated tender failure")
        return TunepsListResponse.model_validate(
            _load_json(TENDER_FIXTURES_DIR / "list_page_sample.json")
        )

    def get_tender_detail(self, ep_bid_master_id: int) -> TunepsDetailResponse:
        self.calls.append(f"get_tender_detail:{ep_bid_master_id}")
        return TunepsDetailResponse.model_validate(
            _load_json(TENDER_FIXTURES_DIR / "tender_detail_1.json")
        )

    def search_consultations(self, **_kwargs: Any) -> TunepsConsultationListResponse:
        self.calls.append("search_consultations")
        return TunepsConsultationListResponse.model_validate(
            _load_json(FIXTURES_DIR / "list_page_sample.json")
        )

    def get_consultation_detail(
        self, sp_shop_master_id: int
    ) -> TunepsConsultationDetailResponse:
        self.calls.append(f"get_consultation_detail:{sp_shop_master_id}")
        return TunepsConsultationDetailResponse.model_validate(
            _load_json(FIXTURES_DIR / "consultation_detail_1.json")
        )

    def close(self) -> None:
        pass


def test_normalize_consultation_fixture() -> None:
    raw = _load_json(FIXTURES_DIR / "consultation_detail_1.json")
    detail = TunepsConsultationDetailResponse.model_validate(raw).payload
    payload = normalize_tuneps_consultation(detail)

    assert payload.notice_type == NoticeType.CONSULTATION.value
    assert payload.source_reference == str(detail.spShopMasterId)
    assert payload.estimated_budget is None
    assert payload.source_url is not None
    assert "/portail/consultations/consultationdetails/" in payload.source_url


def test_same_source_reference_tender_and_consultation_do_not_collide(
    db: Session,
) -> None:
    raw_cons = _load_json(FIXTURES_DIR / "consultation_detail_1.json")
    cons_detail = TunepsConsultationDetailResponse.model_validate(raw_cons).payload
    cons_payload = normalize_tuneps_consultation(cons_detail)

    tender_payload = cons_payload.model_copy(
        update={
            "notice_type": NoticeType.TENDER.value,
            "title": "AO homonyme pour test de non-collision",
        }
    )

    svc = TenderService(db)
    res_t = svc.upsert_collected_tender(
        tender_payload, collection_run_id=None, source_name="tuneps"
    )
    res_c = svc.upsert_collected_tender(
        cons_payload, collection_run_id=None, source_name="tuneps"
    )

    assert res_t.tender_id is not None
    assert res_c.tender_id is not None
    assert res_t.tender_id != res_c.tender_id

    t_row = db.get(Tender, res_t.tender_id)
    c_row = db.get(Tender, res_c.tender_id)
    assert t_row is not None and t_row.notice_type == NoticeType.TENDER.value
    assert c_row is not None and c_row.notice_type == NoticeType.CONSULTATION.value


def test_collect_all_stops_when_tenders_blocked(db: Session) -> None:
    fake_client = _FakeAllClient(block_tenders=True)
    collector = TunepsCollector(db, client=fake_client, max_requests_per_run=10)
    tender_run, consultation_run = collector.collect_all()

    assert tender_run.status == CollectionRunStatus.BLOCKED
    assert consultation_run is None
    assert "search_consultations" not in fake_client.calls


def test_collect_all_continues_when_tenders_failed(db: Session) -> None:
    fake_client = _FakeAllClient(fail_tenders=True)
    collector = TunepsCollector(db, client=fake_client, max_requests_per_run=10)
    tender_run, consultation_run = collector.collect_all()

    assert tender_run.status == CollectionRunStatus.FAILED
    assert consultation_run is not None
    assert "search_consultations" in fake_client.calls


def test_watermark_is_scoped_by_notice_type(db: Session) -> None:
    fake_client = _FakeAllClient()
    collector = TunepsCollector(db, client=fake_client, max_requests_per_run=6)
    cons_run = collector.collect(notice_type=NoticeType.CONSULTATION.value)

    assert cons_run.status in (
        CollectionRunStatus.SUCCESS,
        CollectionRunStatus.PARTIAL,
    )
    import uuid

    pid = (
        uuid.UUID(cons_run.details["profile_id"])
        if cons_run.details and cons_run.details.get("profile_id")
        else None
    )
    assert (
        get_profile_watermark(db, pid, notice_type=NoticeType.CONSULTATION.value)
        is not None
    )
    assert (
        get_profile_watermark(db, pid, notice_type=NoticeType.TENDER.value) is None
    )


def test_consultations_endpoints_rbac_and_open_list(
    client: TestClient,
    superuser_token_headers: dict[str, str],
) -> None:
    r_unauth = client.post(f"{settings.API_V1_STR}/collection-runs/tuneps-consultations")
    assert r_unauth.status_code == 401

    r_open = client.get(
        f"{settings.API_V1_STR}/collector/consultations/open",
        headers=superuser_token_headers,
    )
    assert r_open.status_code == 200
    body = r_open.json()
    assert "data" in body
    assert "total_open" in body

    with patch.object(settings, "TUNEPS_COLLECTOR_ENABLED", False):
        r_disabled = client.post(
            f"{settings.API_V1_STR}/collection-runs/tuneps-all",
            headers=superuser_token_headers,
        )
        assert r_disabled.status_code == 403


def test_collector_live_filters_by_notice_type(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
) -> None:
    import uuid
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    since = (now - timedelta(minutes=5)).isoformat()

    tender = Tender(
        title="Live Tender Filter Test",
        reference_number=f"LT-{uuid.uuid4().hex[:6]}",
        public_buyer="STEG",
        source_name="tuneps",
        notice_type=NoticeType.TENDER.value,
        source_reference=f"lt-{uuid.uuid4().hex[:6]}",
        dedup_fingerprint=uuid.uuid4().hex,
        submission_deadline=now + timedelta(days=10),
        is_demo=False,
    )
    consultation = Tender(
        title="Live Consultation Filter Test",
        reference_number=f"LC-{uuid.uuid4().hex[:6]}",
        public_buyer="ANME",
        source_name="tuneps",
        notice_type=NoticeType.CONSULTATION.value,
        source_reference=f"lc-{uuid.uuid4().hex[:6]}",
        dedup_fingerprint=uuid.uuid4().hex,
        submission_deadline=now + timedelta(days=10),
        is_demo=False,
    )
    db.add(tender)
    db.add(consultation)
    db.commit()
    db.refresh(tender)
    db.refresh(consultation)

    r_tenders = client.get(
        f"{settings.API_V1_STR}/collector/live",
        params={"since": since},
        headers=superuser_token_headers,
    )
    assert r_tenders.status_code == 200
    tender_ids = {item["id"] for item in r_tenders.json()["items"]}
    assert str(tender.id) in tender_ids
    assert str(consultation.id) not in tender_ids

    r_consultations = client.get(
        f"{settings.API_V1_STR}/collector/consultations/live",
        params={"since": since},
        headers=superuser_token_headers,
    )
    assert r_consultations.status_code == 200
    consultation_ids = {item["id"] for item in r_consultations.json()["items"]}
    assert str(consultation.id) in consultation_ids
    assert str(tender.id) not in consultation_ids
