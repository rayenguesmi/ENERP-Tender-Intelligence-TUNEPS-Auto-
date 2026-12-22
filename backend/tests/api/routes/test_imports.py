import csv
import io
import uuid
from collections.abc import Generator
from datetime import UTC, datetime

import openpyxl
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
    TenderUpdate,
    UserCreate,
)
from app.services.import_service import IMPORT_COLUMNS, sanitize_spreadsheet_cell
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string


@pytest.fixture(autouse=True)
def _cleanup_import_test_data(db: Session) -> Generator[None]:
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


def _make_csv_bytes(rows: list[list[str]], *, with_bom: bool = True) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(list(IMPORT_COLUMNS))
    for row in rows:
        writer.writerow(row)
    encoding = "utf-8-sig" if with_bom else "utf-8"
    return buf.getvalue().encode(encoding)


def _make_xlsx_bytes(rows: list[list[object]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(list(IMPORT_COLUMNS))
    for row in rows:
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_import_template_download_csv_and_xlsx(
    client: TestClient, db: Session
) -> None:
    headers = _create_role_headers(client, db, RoleName.COMMERCIAL_MANAGER)

    r_csv = client.get(
        f"{settings.API_V1_STR}/imports/template",
        params={"format": "csv"},
        headers=headers,
    )
    assert r_csv.status_code == 200
    assert "text/csv" in r_csv.headers["content-type"]
    decoded = r_csv.content.decode("utf-8-sig")
    assert "reference_number,title,public_buyer" in decoded

    r_xlsx = client.get(
        f"{settings.API_V1_STR}/imports/template",
        params={"format": "xlsx"},
        headers=headers,
    )
    assert r_xlsx.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r_xlsx.content), read_only=True)
    ws = wb.active
    assert ws is not None
    first_row = next(ws.iter_rows(values_only=True))
    assert list(first_row) == list(IMPORT_COLUMNS)
    wb.close()


def test_import_valid_csv_dates_empty_cells_and_idempotent_rerun(
    client: TestClient, db: Session
) -> None:
    headers = _create_role_headers(client, db, RoleName.COMMERCIAL_MANAGER)
    ref_1 = f"IMP-CSV-{uuid.uuid4().hex[:6]}"
    ref_2 = f"IMP-CSV-{uuid.uuid4().hex[:6]}"

    csv_bytes = _make_csv_bytes(
        [
            [
                ref_1,
                "Centrale solaire 50 kWc",
                "STEG",
                "",
                "photovoltaic_solar",
                "01/06/2026",
                "30/06/2026",
                "Sfax",
                "120000.500",
                "TND",
                f"MAN-{ref_1}",
                "",
            ],
            [
                ref_2,
                "Pompes immergées",
                "SONEDE",
                "Fourniture pompes",
                "Pompage et hydraulique",
                "2026-06-05T08:00:00",
                "2026-07-05T12:00:00",
                "",
                "",
                "",
                "",
                "",
            ],
        ],
        with_bom=True,
    )

    r1 = client.post(
        f"{settings.API_V1_STR}/imports/tenders",
        headers=headers,
        files={"file": ("tenders.csv", csv_bytes, "text/csv")},
        data={"dry_run": "false"},
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["dry_run"] is False
    assert body1["total_rows"] == 2
    assert body1["created_count"] == 2
    assert body1["error_count"] == 0
    assert body1["collection_run_status"] == CollectionRunStatus.SUCCESS.value

    t1 = db.exec(select(Tender).where(Tender.reference_number == ref_1)).first()
    t2 = db.exec(select(Tender).where(Tender.reference_number == ref_2)).first()
    assert t1 is not None and t2 is not None
    assert t1.source_name == "manual_import"
    assert t1.is_demo is False
    assert t1.description is None  # empty cell -> NULL
    # 01/06/2026 00:00 Africa/Tunis (UTC+1) -> 2026-05-31 23:00 UTC
    assert t1.publication_date == datetime(2026, 5, 31, 23, 0, tzinfo=UTC)
    assert t2.estimated_budget is None
    assert t2.location is None

    # Idempotent re-run -> 2 skipped, 0 created, no duplicates
    r2 = client.post(
        f"{settings.API_V1_STR}/imports/tenders",
        headers=headers,
        files={"file": ("tenders.csv", csv_bytes, "text/csv")},
        data={"dry_run": "false"},
    )
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["created_count"] == 0
    assert body2["updated_count"] == 0
    assert body2["skipped_count"] == 2
    assert len(list(db.exec(select(Tender).where(Tender.reference_number == ref_1)).all())) == 1


def test_import_valid_xlsx(client: TestClient, db: Session) -> None:
    headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)
    ref = f"IMP-XLSX-{uuid.uuid4().hex[:6]}"
    xlsx_bytes = _make_xlsx_bytes(
        [
            [
                ref,
                "Station filtration eau",
                "ONAS",
                "Filtration",
                "water_treatment",
                "2026-06-01",
                "2026-06-25",
                "Tunis",
                45000,
                "TND",
                f"XLSX-{ref}",
                "https://example.org/t/1",
            ]
        ]
    )

    r = client.post(
        f"{settings.API_V1_STR}/imports/tenders",
        headers=headers,
        files={
            "file": (
                "tenders.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"dry_run": "false"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["created_count"] == 1
    assert body["error_count"] == 0


def test_import_validation_errors_empty_extension_too_many_rows(
    client: TestClient, db: Session
) -> None:
    headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)

    # Empty file
    r_empty = client.post(
        f"{settings.API_V1_STR}/imports/tenders",
        headers=headers,
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert r_empty.status_code == 400

    # Wrong extension
    r_ext = client.post(
        f"{settings.API_V1_STR}/imports/tenders",
        headers=headers,
        files={"file": ("tenders.txt", b"hello", "text/plain")},
    )
    assert r_ext.status_code == 400

    # > 1000 rows
    rows = [
        [
            f"REF-{i}",
            f"Titre appel offres {i}",
            "STEG",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
        ]
        for i in range(settings.MAX_IMPORT_ROWS + 1)
    ]
    too_many = _make_csv_bytes(rows, with_bom=False)
    r_many = client.post(
        f"{settings.API_V1_STR}/imports/tenders",
        headers=headers,
        files={"file": ("many.csv", too_many, "text/csv")},
    )
    assert r_many.status_code == 400


def test_import_invalid_row_in_middle_continues_and_marks_partial(
    client: TestClient, db: Session
) -> None:
    headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)
    ref_ok_1 = f"PART-1-{uuid.uuid4().hex[:6]}"
    ref_ok_2 = f"PART-2-{uuid.uuid4().hex[:6]}"
    csv_bytes = _make_csv_bytes(
        [
            [ref_ok_1, "Premier AO valide", "STEG", "", "", "", "", "", "", "", "", ""],
            ["", "Ligne sans référence", "STEG", "", "", "", "", "", "", "", "", ""],
            [ref_ok_2, "Troisième AO valide", "SONEDE", "", "", "", "", "", "", "", "", ""],
        ]
    )

    r = client.post(
        f"{settings.API_V1_STR}/imports/tenders",
        headers=headers,
        files={"file": ("partial.csv", csv_bytes, "text/csv")},
        data={"dry_run": "false"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["total_rows"] == 3
    assert body["created_count"] == 2
    assert body["error_count"] == 1
    assert body["collection_run_status"] == CollectionRunStatus.PARTIAL.value
    assert body["rows"][1]["row_number"] == 3
    assert body["rows"][1]["outcome"] == "error"
    assert "reference_number" in (body["rows"][1]["message"] or "")


def test_import_dry_run_writes_nothing_to_database(
    client: TestClient, db: Session
) -> None:
    headers = _create_role_headers(client, db, RoleName.COMMERCIAL_MANAGER)
    ref = f"DRY-{uuid.uuid4().hex[:6]}"
    csv_bytes = _make_csv_bytes(
        [[ref, "Test dry run", "STEG", "", "", "", "", "", "", "", "", ""]]
    )

    r = client.post(
        f"{settings.API_V1_STR}/imports/tenders",
        headers=headers,
        files={"file": ("dry.csv", csv_bytes, "text/csv")},
        data={"dry_run": "true"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["dry_run"] is True
    assert body["collection_run_id"] is None
    assert body["created_count"] == 1
    assert db.exec(select(Tender).where(Tender.reference_number == ref)).first() is None
    assert db.exec(select(CollectionRun)).first() is None


def test_import_rbac_and_concurrent_lock(client: TestClient, db: Session) -> None:
    csv_bytes = _make_csv_bytes(
        [[f"RBAC-{uuid.uuid4().hex[:6]}", "Test RBAC", "STEG", "", "", "", "", "", "", "", "", ""]]
    )

    # Unauthenticated -> 401
    assert (
        client.post(
            f"{settings.API_V1_STR}/imports/tenders",
            files={"file": ("t.csv", csv_bytes, "text/csv")},
        ).status_code
        == 401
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
                f"{settings.API_V1_STR}/imports/template", headers=headers
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"{settings.API_V1_STR}/imports/tenders",
                headers=headers,
                files={"file": ("t.csv", csv_bytes, "text/csv")},
            ).status_code
            == 403
        )

    # Running manual_import lock -> 409 Conflict
    admin_headers = _create_role_headers(client, db, RoleName.ADMINISTRATOR)
    running = CollectionRun(
        source_name="manual_import", status=CollectionRunStatus.RUNNING
    )
    db.add(running)
    db.commit()

    r_locked = client.post(
        f"{settings.API_V1_STR}/imports/tenders",
        headers=admin_headers,
        files={"file": ("t.csv", csv_bytes, "text/csv")},
        data={"dry_run": "false"},
    )
    assert r_locked.status_code == 409


def test_formula_injection_sanitization_and_literal_import() -> None:
    assert sanitize_spreadsheet_cell("=CMD|'/C calc'!A0") == "'=CMD|'/C calc'!A0"
    assert sanitize_spreadsheet_cell("+SUM(A1:A2)") == "'+SUM(A1:A2)"
    assert sanitize_spreadsheet_cell("-1+1") == "'-1+1"
    assert sanitize_spreadsheet_cell("@SUM(1,2)") == "'@SUM(1,2)"
    assert sanitize_spreadsheet_cell("Texte normal") == "Texte normal"
