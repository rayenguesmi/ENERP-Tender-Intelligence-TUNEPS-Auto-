from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import crud
from app.core.config import settings
from app.models import (
    Role,
    RoleName,
    Tender,
    TenderCategory,
    TenderUpdate,
    UserCreate,
)
from app.services.storage import (
    LocalFileStorage,
    StorageSecurityError,
    build_safe_storage_key,
)
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string


def _create_user_with_role(
    client: TestClient, db: Session, role_name: RoleName
) -> tuple[dict[str, str], str]:
    role = db.exec(select(Role).where(Role.name == role_name)).first()
    assert role is not None
    email = random_email()
    password = random_lower_string()
    crud.create_user(
        session=db,
        user_create=UserCreate(email=email, password=password, role_id=role.id),
    )
    headers = user_authentication_headers(
        client=client, email=email, password=password
    )
    return headers, email


def _create_sample_tender(
    client: TestClient,
    headers: dict[str, str],
    *,
    title: str = "Centrale photovoltaïque 100 kWc",
    reference_number: str | None = None,
    public_buyer: str = "STEG",
    category_id: str | None = None,
    status: str = "new",
    publication_date: datetime | None = None,
    submission_deadline: datetime | None = None,
    source_reference: str | None = None,
) -> dict[str, Any]:
    ref = reference_number or f"AO-{random_lower_string()[:8].upper()}"
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "title": title,
        "reference_number": ref,
        "public_buyer": public_buyer,
        "description": "Description technique détaillée",
        "category_id": category_id,
        "publication_date": (publication_date or (now - timedelta(days=2))).isoformat(),
        "submission_deadline": (
            submission_deadline or (now + timedelta(days=10))
        ).isoformat(),
        "location": "Tunis",
        "estimated_budget": 150000.5,
        "currency": "TND",
        "source_name": "manual",
        "source_url": "https://example.org/tenders/1",
        "source_reference": source_reference or f"SRC-{ref}",
        "status": status,
    }
    response = client.post(
        f"{settings.API_V1_STR}/tenders/",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def test_create_list_detail_and_delete_tender(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    pv_cat = db.exec(
        select(TenderCategory).where(TenderCategory.code == "photovoltaic_solar")
    ).first()
    assert pv_cat is not None

    created = _create_sample_tender(
        client,
        superuser_token_headers,
        title="Installation PV Toiture Sfax",
        category_id=str(pv_cat.id),
    )
    tender_id = created["id"]
    assert created["category"]["code"] == "photovoltaic_solar"
    assert len(created["history"]) == 1
    assert created["history"][0]["change_type"] == "created"

    # Detail
    detail_resp = client.get(
        f"{settings.API_V1_STR}/tenders/{tender_id}",
        headers=superuser_token_headers,
    )
    assert detail_resp.status_code == 200
    assert detail_resp.json()["title"] == "Installation PV Toiture Sfax"

    # List
    list_resp = client.get(
        f"{settings.API_V1_STR}/tenders/",
        headers=superuser_token_headers,
    )
    assert list_resp.status_code == 200
    assert any(item["id"] == tender_id for item in list_resp.json()["data"])

    # Duplicate source_reference conflict
    dup_resp = client.post(
        f"{settings.API_V1_STR}/tenders/",
        headers=superuser_token_headers,
        json={
            "title": "Autre titre",
            "reference_number": "AO-DUP",
            "public_buyer": "SONEDE",
            "source_name": "manual",
            "source_reference": created["source_reference"],
        },
    )
    assert dup_resp.status_code == 409

    # Invalid dates (deadline earlier than publication_date)
    now = datetime.now(UTC)
    bad_dates_resp = client.post(
        f"{settings.API_V1_STR}/tenders/",
        headers=superuser_token_headers,
        json={
            "title": "Dates invalides",
            "reference_number": "AO-BAD-DATE",
            "public_buyer": "SONEDE",
            "publication_date": now.isoformat(),
            "submission_deadline": (now - timedelta(days=1)).isoformat(),
        },
    )
    assert bad_dates_resp.status_code == 422

    # Delete
    del_resp = client.delete(
        f"{settings.API_V1_STR}/tenders/{tender_id}",
        headers=superuser_token_headers,
    )
    assert del_resp.status_code == 200

    missing_resp = client.get(
        f"{settings.API_V1_STR}/tenders/{tender_id}",
        headers=superuser_token_headers,
    )
    assert missing_resp.status_code == 404


def test_search_filter_sort_and_pagination(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    cats = {cat.code: str(cat.id) for cat in db.exec(select(TenderCategory)).all()}
    now = datetime.now(UTC)

    t1 = _create_sample_tender(
        client,
        superuser_token_headers,
        title="Pompage Solaire Alpha",
        reference_number="REF-ALPHA-01",
        public_buyer="SONEDE",
        category_id=cats["pumping_hydraulics"],
        status="new",
        publication_date=now - timedelta(days=10),
        submission_deadline=now + timedelta(days=5),
    )
    t2 = _create_sample_tender(
        client,
        superuser_token_headers,
        title="Filtration Eau Beta",
        reference_number="REF-BETA-02",
        public_buyer="ONAS",
        category_id=cats["water_treatment"],
        status="qualified",
        publication_date=now - timedelta(days=3),
        submission_deadline=now + timedelta(days=20),
    )
    t3 = _create_sample_tender(
        client,
        superuser_token_headers,
        title="Maintenance Gamma",
        reference_number="REF-GAMMA-03",
        public_buyer="STEG",
        category_id=cats["maintenance_services"],
        status="under_review",
        publication_date=now - timedelta(days=1),
        submission_deadline=now + timedelta(days=30),
    )

    try:
        # Search by title / reference / buyer
        r_title = client.get(
            f"{settings.API_V1_STR}/tenders/",
            headers=superuser_token_headers,
            params={"search": "Alpha"},
        )
        assert r_title.status_code == 200
        assert [i["id"] for i in r_title.json()["data"]] == [t1["id"]]

        r_ref = client.get(
            f"{settings.API_V1_STR}/tenders/",
            headers=superuser_token_headers,
            params={"search": "BETA-02"},
        )
        assert [i["id"] for i in r_ref.json()["data"]] == [t2["id"]]

        r_buyer = client.get(
            f"{settings.API_V1_STR}/tenders/",
            headers=superuser_token_headers,
            params={"search": "STEG"},
        )
        assert any(i["id"] == t3["id"] for i in r_buyer.json()["data"])

        # Filter by category & status
        r_cat = client.get(
            f"{settings.API_V1_STR}/tenders/",
            headers=superuser_token_headers,
            params={"category_id": cats["water_treatment"], "status": "qualified"},
        )
        assert [i["id"] for i in r_cat.json()["data"]] == [t2["id"]]

        # Filter by deadline window
        r_deadline = client.get(
            f"{settings.API_V1_STR}/tenders/",
            headers=superuser_token_headers,
            params={
                "deadline_from": (now + timedelta(days=1)).isoformat(),
                "deadline_to": (now + timedelta(days=7)).isoformat(),
            },
        )
        assert [i["id"] for i in r_deadline.json()["data"]] == [t1["id"]]

        # Pagination + sorting
        r_page1 = client.get(
            f"{settings.API_V1_STR}/tenders/",
            headers=superuser_token_headers,
            params={"sort_by": "title", "sort_order": "asc", "page": 1, "page_size": 2},
        )
        assert r_page1.status_code == 200
        page1_data = r_page1.json()
        assert page1_data["count"] >= 3
        assert len(page1_data["data"]) == 2
        titles_page1 = [i["title"] for i in page1_data["data"]]
        assert titles_page1 == sorted(titles_page1)

        r_page2 = client.get(
            f"{settings.API_V1_STR}/tenders/",
            headers=superuser_token_headers,
            params={"sort_by": "title", "sort_order": "asc", "page": 2, "page_size": 2},
        )
        assert len(r_page2.json()["data"]) >= 1
    finally:
        for tid in (t1["id"], t2["id"], t3["id"]):
            client.delete(
                f"{settings.API_V1_STR}/tenders/{tid}",
                headers=superuser_token_headers,
            )


def test_immutable_change_history_preserves_all_versions(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    comm_headers, comm_email = _create_user_with_role(
        client, db, RoleName.COMMERCIAL_MANAGER
    )
    created = _create_sample_tender(
        client,
        comm_headers,
        title="Titre Initial",
        status="new",
    )
    tender_id = created["id"]

    try:
        # First update
        r1 = client.patch(
            f"{settings.API_V1_STR}/tenders/{tender_id}",
            headers=comm_headers,
            json={"title": "Titre Révisé 1", "status": "under_review"},
        )
        assert r1.status_code == 200

        # Second update on the same fields
        r2 = client.patch(
            f"{settings.API_V1_STR}/tenders/{tender_id}",
            headers=superuser_token_headers,
            json={"title": "Titre Révisé 2", "status": "qualified"},
        )
        assert r2.status_code == 200

        hist_resp = client.get(
            f"{settings.API_V1_STR}/tenders/{tender_id}/history",
            headers=comm_headers,
        )
        assert hist_resp.status_code == 200
        history = hist_resp.json()

        title_changes = [h for h in history if h["field_name"] == "title"]
        assert len(title_changes) == 2
        assert {
            (c["old_value"], c["new_value"]) for c in title_changes
        } == {
            ("Titre Initial", "Titre Révisé 1"),
            ("Titre Révisé 1", "Titre Révisé 2"),
        }
        assert any(c["changed_by_email"] == comm_email for c in title_changes)
        assert any(
            c["changed_by_email"] == settings.FIRST_SUPERUSER for c in title_changes
        )

        # Ensure DB rows are preserved immutably
        db_entries = db.exec(
            select(TenderUpdate).where(TenderUpdate.tender_id == created["id"])
        ).all()
        assert len(db_entries) >= 5  # created + 2*2 field updates
    finally:
        client.delete(
            f"{settings.API_V1_STR}/tenders/{tender_id}",
            headers=superuser_token_headers,
        )


def test_rbac_authorization_matrix(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    comm_headers, _ = _create_user_with_role(client, db, RoleName.COMMERCIAL_MANAGER)
    tech_headers, _ = _create_user_with_role(client, db, RoleName.TECHNICAL_MANAGER)
    mgmt_headers, _ = _create_user_with_role(client, db, RoleName.MANAGEMENT)
    ro_headers, _ = _create_user_with_role(client, db, RoleName.READ_ONLY)

    # Read-only and Management and Technical cannot create tenders
    for blocked_headers in (ro_headers, mgmt_headers, tech_headers):
        resp = client.post(
            f"{settings.API_V1_STR}/tenders/",
            headers=blocked_headers,
            json={
                "title": "Interdit",
                "reference_number": "AO-NOPE",
                "public_buyer": "STEG",
            },
        )
        assert resp.status_code == 403

    # Commercial manager creates tender
    created = _create_sample_tender(client, comm_headers)
    tender_id = created["id"]

    try:
        # All roles can read
        for allowed_headers in (ro_headers, mgmt_headers, tech_headers, comm_headers):
            assert (
                client.get(
                    f"{settings.API_V1_STR}/tenders/{tender_id}",
                    headers=allowed_headers,
                ).status_code
                == 200
            )

        # Technical manager CAN update technical notes, CANNOT do commercial full update or delete
        tech_ok = client.patch(
            f"{settings.API_V1_STR}/tenders/{tender_id}/technical",
            headers=tech_headers,
            json={"technical_notes": "Onduleurs IP65 requis"},
        )
        assert tech_ok.status_code == 200
        assert tech_ok.json()["technical_notes"] == "Onduleurs IP65 requis"

        assert (
            client.patch(
                f"{settings.API_V1_STR}/tenders/{tender_id}",
                headers=tech_headers,
                json={"status": "qualified"},
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"{settings.API_V1_STR}/tenders/{tender_id}",
                headers=tech_headers,
            ).status_code
            == 403
        )

        # Read-only and Management cannot update technical notes or delete
        for blocked_headers in (ro_headers, mgmt_headers):
            assert (
                client.patch(
                    f"{settings.API_V1_STR}/tenders/{tender_id}/technical",
                    headers=blocked_headers,
                    json={"technical_notes": "Non autorisé"},
                ).status_code
                == 403
            )
            assert (
                client.delete(
                    f"{settings.API_V1_STR}/tenders/{tender_id}",
                    headers=blocked_headers,
                ).status_code
                == 403
            )
    finally:
        client.delete(
            f"{settings.API_V1_STR}/tenders/{tender_id}",
            headers=superuser_token_headers,
        )


def test_document_upload_validation_storage_and_download(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "DOCUMENT_STORAGE_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "MAX_DOCUMENT_UPLOAD_BYTES", 1024)

    tech_headers, _ = _create_user_with_role(client, db, RoleName.TECHNICAL_MANAGER)
    ro_headers, _ = _create_user_with_role(client, db, RoleName.READ_ONLY)

    created = _create_sample_tender(client, superuser_token_headers)
    tender_id = created["id"]

    try:
        # Read-only cannot upload
        assert (
            client.post(
                f"{settings.API_V1_STR}/tenders/{tender_id}/documents",
                headers=ro_headers,
                files={"file": ("doc.pdf", b"%PDF-1.4\nhello", "application/pdf")},
                data={"document_type": "cahier_charges"},
            ).status_code
            == 403
        )

        # Reject non-pdf extension
        bad_ext = client.post(
            f"{settings.API_V1_STR}/tenders/{tender_id}/documents",
            headers=tech_headers,
            files={"file": ("script.exe", b"%PDF-1.4\n", "application/pdf")},
        )
        assert bad_ext.status_code == 400

        # Reject invalid MIME type
        bad_mime = client.post(
            f"{settings.API_V1_STR}/tenders/{tender_id}/documents",
            headers=tech_headers,
            files={"file": ("fake.pdf", b"%PDF-1.4\n", "text/plain")},
        )
        assert bad_mime.status_code == 400

        # Reject non-PDF magic bytes
        bad_magic = client.post(
            f"{settings.API_V1_STR}/tenders/{tender_id}/documents",
            headers=tech_headers,
            files={"file": ("not_pdf.pdf", b"<html>evil</html>", "application/pdf")},
        )
        assert bad_magic.status_code == 400

        # Reject oversized PDF
        too_big = client.post(
            f"{settings.API_V1_STR}/tenders/{tender_id}/documents",
            headers=tech_headers,
            files={"file": ("big.pdf", b"%PDF-1.4\n" + (b"0" * 2048), "application/pdf")},
        )
        assert too_big.status_code == 413

        # Valid upload with path traversal characters in original filename
        valid_pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
        upload_resp = client.post(
            f"{settings.API_V1_STR}/tenders/{tender_id}/documents",
            headers=tech_headers,
            files={"file": ("../../etc/cahier des charges.pdf", valid_pdf, "application/pdf")},
            data={"document_type": "cahier_charges"},
        )
        assert upload_resp.status_code == 201, upload_resp.text
        doc_data = upload_resp.json()
        assert ".." not in doc_data["file_name"]
        assert "/" not in doc_data["file_name"]
        assert doc_data["file_size"] == len(valid_pdf)
        doc_id = doc_data["id"]

        # Unauthenticated download rejected
        unauth_dl = client.get(
            f"{settings.API_V1_STR}/tenders/{tender_id}/documents/{doc_id}/download"
        )
        assert unauth_dl.status_code in (401, 403)

        # Authorized download succeeds with nosniff
        dl_resp = client.get(
            f"{settings.API_V1_STR}/tenders/{tender_id}/documents/{doc_id}/download",
            headers=ro_headers,
        )
        assert dl_resp.status_code == 200
        assert dl_resp.content == valid_pdf
        assert dl_resp.headers.get("x-content-type-options") == "nosniff"
        assert "application/pdf" in dl_resp.headers.get("content-type", "")

        # Verify storage path-traversal guard directly
        storage = LocalFileStorage(tmp_path)
        with pytest.raises(StorageSecurityError):
            storage.save_bytes("../escape.pdf", b"%PDF-1.4")
        _, safe_key = build_safe_storage_key(
            Tender.model_validate(
                {"id": tender_id, "title": "t", "reference_number": "r", "public_buyer": "b", "dedup_fingerprint": "f"}
            ).id,
            "..\\..\\evil.pdf",
        )
        assert safe_key.startswith(f"tenders/{tender_id}/")
        assert ".." not in safe_key
    finally:
        client.delete(
            f"{settings.API_V1_STR}/tenders/{tender_id}",
            headers=superuser_token_headers,
        )
