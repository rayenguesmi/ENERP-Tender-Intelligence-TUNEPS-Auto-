import csv
import io
import re
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import openpyxl
from fastapi import HTTPException, UploadFile, status
from pydantic import ValidationError
from sqlmodel import Session

from app.core.config import settings
from app.models import CollectionRunStatus, User, get_datetime_utc
from app.repositories.tender_repository import TenderRepository
from app.schemas import (
    CollectedTenderPayload,
    ImportRowOutcome,
    ImportRowResult,
    TenderImportResponse,
    UpsertAction,
)
from app.services.collection_run_service import (
    CollectionRunAlreadyRunningError,
    CollectionRunService,
)
from app.services.tender_service import (
    COLLECTOR_UPDATABLE_FIELDS,
    MANUAL_IMPORT_SOURCE_NAME,
    TenderDomainError,
    TenderService,
    _serialize_field_value,
    compute_dedup_fingerprint,
)

TUNIS_TZ = ZoneInfo("Africa/Tunis")
ALLOWED_IMPORT_EXTENSIONS = frozenset({".csv", ".xlsx"})
FORMULA_PREFIXES = ("=", "+", "-", "@")

IMPORT_COLUMNS: tuple[str, ...] = (
    "reference_number",
    "title",
    "public_buyer",
    "description",
    "category",
    "publication_date",
    "submission_deadline",
    "location",
    "estimated_budget",
    "currency",
    "source_reference",
    "source_url",
)
REQUIRED_IMPORT_COLUMNS = frozenset({"reference_number", "title", "public_buyer"})

TEMPLATE_EXAMPLE_ROW: tuple[str, ...] = (
    "EXEMPLE-2026-001",
    "Fourniture et installation centrale photovoltaïque 100 kWc",
    "STEG",
    "Ligne d'exemple à remplacer par vos données",
    "photovoltaic_solar",
    "01/06/2026",
    "30/06/2026",
    "Tunis",
    "250000.000",
    "TND",
    "MAN-2026-001",
    "https://example.org/appel-offres/exemple-001",
)

_FR_DATE_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})(?:\s+(\d{2}):(\d{2}))?$")


def sanitize_spreadsheet_cell(value: str) -> str:
    """Neutralize potential CSV/Excel formula injection on export."""
    stripped = value.lstrip(" \t\r\n")
    if stripped.startswith(FORMULA_PREFIXES):
        return f"'{value}"
    return value


def build_template_csv() -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([sanitize_spreadsheet_cell(col) for col in IMPORT_COLUMNS])
    writer.writerow([sanitize_spreadsheet_cell(val) for val in TEMPLATE_EXAMPLE_ROW])
    return buf.getvalue().encode("utf-8-sig")


def build_template_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Tenders"
    ws.append([sanitize_spreadsheet_cell(col) for col in IMPORT_COLUMNS])
    ws.append([sanitize_spreadsheet_cell(val) for val in TEMPLATE_EXAMPLE_ROW])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _clean_cell(raw_value: object) -> str | None:
    if raw_value is None:
        return None
    if isinstance(raw_value, bool):
        return str(raw_value)
    text = str(raw_value).strip()
    return text if text != "" else None


def parse_import_date(raw_value: object) -> datetime | None:
    if raw_value is None:
        return None
    if isinstance(raw_value, datetime):
        dt = (
            raw_value.replace(tzinfo=TUNIS_TZ)
            if raw_value.tzinfo is None
            else raw_value
        )
        return dt.astimezone(UTC)
    if isinstance(raw_value, date):
        return datetime(
            raw_value.year, raw_value.month, raw_value.day, tzinfo=TUNIS_TZ
        ).astimezone(UTC)

    text = _clean_cell(raw_value)
    if text is None:
        return None

    fr_match = _FR_DATE_RE.match(text)
    if fr_match:
        day, month, year = (
            int(fr_match.group(1)),
            int(fr_match.group(2)),
            int(fr_match.group(3)),
        )
        hour = int(fr_match.group(4)) if fr_match.group(4) is not None else 0
        minute = int(fr_match.group(5)) if fr_match.group(5) is not None else 0
        try:
            return datetime(year, month, day, hour, minute, tzinfo=TUNIS_TZ).astimezone(
                UTC
            )
        except ValueError as exc:
            raise ValueError(f"Date invalide : {text}") from exc

    iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(iso_candidate)
    except ValueError as exc:
        raise ValueError(
            f"Format de date invalide ({text}) : ISO 8601 ou JJ/MM/AAAA attendu"
        ) from exc

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=TUNIS_TZ)
    return parsed.astimezone(UTC)


def parse_import_budget(raw_value: object) -> Decimal | None:
    if raw_value is None:
        return None
    if isinstance(raw_value, (int, float, Decimal)) and not isinstance(raw_value, bool):
        try:
            dec = Decimal(str(raw_value))
        except InvalidOperation as exc:
            raise ValueError(f"Budget invalide : {raw_value}") from exc
    else:
        text = _clean_cell(raw_value)
        if text is None:
            return None
        normalized = text.replace("\u00a0", "").replace(" ", "")
        if "," in normalized and "." not in normalized:
            normalized = normalized.replace(",", ".")
        try:
            dec = Decimal(normalized)
        except InvalidOperation as exc:
            raise ValueError(f"Budget estimé invalide : {text}") from exc

    if not dec.is_finite() or dec < 0:
        raise ValueError("Le budget estimé doit être un nombre positif")
    return dec


class ImportService:
    """Manual CSV/XLSX tender import service reusing TenderService.upsert_collected_tender."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = TenderRepository(session)
        self.tender_service = TenderService(session)
        self.run_service = CollectionRunService(session)

    async def import_tenders(
        self,
        *,
        upload: UploadFile,
        actor: User,
        dry_run: bool = False,
    ) -> TenderImportResponse:
        original_name = Path(upload.filename or "").name
        ext = Path(original_name).suffix.lower()
        if ext not in ALLOWED_IMPORT_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Extension non supportée : fichier .csv ou .xlsx requis",
            )

        max_bytes = settings.MAX_IMPORT_UPLOAD_BYTES
        content = await upload.read(max_bytes + 1)
        if len(content) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Le fichier importé est vide",
            )
        if len(content) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Fichier trop volumineux (max {max_bytes // (1024 * 1024)} Mo)",
            )

        parsed_rows = self._parse_rows(content=content, ext=ext)
        if len(parsed_rows) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Le fichier ne contient aucune ligne de données",
            )
        if len(parsed_rows) > settings.MAX_IMPORT_ROWS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Le fichier dépasse la limite de {settings.MAX_IMPORT_ROWS} lignes",
            )

        category_lookup = self._build_category_lookup()

        if dry_run:
            return self._run_dry_preview(
                parsed_rows=parsed_rows,
                category_lookup=category_lookup,
            )

        try:
            run = self.run_service.start_run(
                source_name=MANUAL_IMPORT_SOURCE_NAME,
                details={
                    "filename": original_name,
                    "initiated_by": str(actor.id),
                },
            )
        except CollectionRunAlreadyRunningError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Un import manuel est déjà en cours d'exécution",
            ) from exc

        results: list[ImportRowResult] = []
        created_count = 0
        updated_count = 0
        skipped_count = 0
        needs_review_count = 0
        error_count = 0
        row_errors: list[dict[str, Any]] = []

        try:
            for row_number, raw_row in parsed_rows:
                ref_preview = _clean_cell(raw_row.get("reference_number"))
                title_preview = _clean_cell(raw_row.get("title"))
                try:
                    payload = self._row_to_payload(raw_row, category_lookup)
                    upsert_res = self.tender_service.upsert_collected_tender(
                        payload,
                        collection_run_id=run.id,
                        source_name=MANUAL_IMPORT_SOURCE_NAME,
                    )
                    if upsert_res.action == UpsertAction.CREATED:
                        created_count += 1
                        outcome = ImportRowOutcome.CREATED
                    elif upsert_res.action == UpsertAction.UPDATED:
                        updated_count += 1
                        outcome = ImportRowOutcome.UPDATED
                    elif upsert_res.action == UpsertAction.SKIPPED:
                        skipped_count += 1
                        outcome = ImportRowOutcome.SKIPPED
                    else:
                        needs_review_count += 1
                        outcome = ImportRowOutcome.NEEDS_REVIEW

                    results.append(
                        ImportRowResult(
                            row_number=row_number,
                            reference_number=payload.reference_number,
                            title=payload.title,
                            outcome=outcome,
                            tender_id=upsert_res.tender_id,
                            changed_fields=upsert_res.changed_fields,
                            message=upsert_res.reason,
                        )
                    )
                except (ValueError, ValidationError, TenderDomainError) as exc:
                    self.session.rollback()
                    error_count += 1
                    err_msg = self._format_error(exc)
                    row_errors.append(
                        {
                            "row_number": row_number,
                            "reference_number": ref_preview,
                            "error": err_msg,
                        }
                    )
                    results.append(
                        ImportRowResult(
                            row_number=row_number,
                            reference_number=ref_preview,
                            title=title_preview,
                            outcome=ImportRowOutcome.ERROR,
                            message=err_msg,
                        )
                    )
        finally:
            total_rows = len(parsed_rows)
            succeeded = created_count + updated_count + skipped_count
            if total_rows > 0 and succeeded == 0 and (error_count > 0 or needs_review_count > 0):
                final_status = CollectionRunStatus.FAILED
            elif error_count > 0 or needs_review_count > 0:
                final_status = CollectionRunStatus.PARTIAL
            else:
                final_status = CollectionRunStatus.SUCCESS

            run.status = final_status
            run.finished_at = get_datetime_utc()
            run.tenders_found = total_rows
            run.tenders_created = created_count
            run.tenders_updated = updated_count
            run.tenders_skipped = skipped_count
            run.error_message = (
                f"{error_count} ligne(s) en erreur" if error_count > 0 else None
            )
            run.details = {
                "filename": original_name,
                "initiated_by": str(actor.id),
                "needs_review_count": needs_review_count,
                "error_count": error_count,
                "row_errors": row_errors[:100],
            }
            self.session.add(run)
            self.session.commit()
            self.session.refresh(run)

        return TenderImportResponse(
            dry_run=False,
            collection_run_id=run.id,
            collection_run_status=run.status,
            total_rows=len(parsed_rows),
            created_count=created_count,
            updated_count=updated_count,
            skipped_count=skipped_count,
            needs_review_count=needs_review_count,
            error_count=error_count,
            rows=results,
        )

    def _run_dry_preview(
        self,
        *,
        parsed_rows: list[tuple[int, dict[str, object]]],
        category_lookup: dict[str, Any],
    ) -> TenderImportResponse:
        results: list[ImportRowResult] = []
        created_count = 0
        updated_count = 0
        skipped_count = 0
        needs_review_count = 0
        error_count = 0

        for row_number, raw_row in parsed_rows:
            ref_preview = _clean_cell(raw_row.get("reference_number"))
            title_preview = _clean_cell(raw_row.get("title"))
            try:
                payload = self._row_to_payload(raw_row, category_lookup)
                outcome, tender_id, changed_fields, reason = self._simulate_upsert(
                    payload
                )
                if outcome == ImportRowOutcome.CREATED:
                    created_count += 1
                elif outcome == ImportRowOutcome.UPDATED:
                    updated_count += 1
                elif outcome == ImportRowOutcome.SKIPPED:
                    skipped_count += 1
                else:
                    needs_review_count += 1

                results.append(
                    ImportRowResult(
                        row_number=row_number,
                        reference_number=payload.reference_number,
                        title=payload.title,
                        outcome=outcome,
                        tender_id=tender_id,
                        changed_fields=changed_fields,
                        message=reason,
                    )
                )
            except (ValueError, ValidationError, TenderDomainError) as exc:
                error_count += 1
                results.append(
                    ImportRowResult(
                        row_number=row_number,
                        reference_number=ref_preview,
                        title=title_preview,
                        outcome=ImportRowOutcome.ERROR,
                        message=self._format_error(exc),
                    )
                )

        return TenderImportResponse(
            dry_run=True,
            collection_run_id=None,
            collection_run_status=None,
            total_rows=len(parsed_rows),
            created_count=created_count,
            updated_count=updated_count,
            skipped_count=skipped_count,
            needs_review_count=needs_review_count,
            error_count=error_count,
            rows=results,
        )

    def _simulate_upsert(
        self, payload: CollectedTenderPayload
    ) -> tuple[ImportRowOutcome, Any, list[str], str | None]:
        normalized_title = payload.title.strip()
        normalized_ref = payload.reference_number.strip()
        normalized_buyer = payload.public_buyer.strip()
        normalized_source_ref = (
            payload.source_reference.strip()
            if payload.source_reference and payload.source_reference.strip()
            else None
        )
        fingerprint = compute_dedup_fingerprint(
            MANUAL_IMPORT_SOURCE_NAME,
            normalized_ref,
            normalized_buyer,
            normalized_title,
        )

        existing = None
        if normalized_source_ref is not None:
            existing = self.repo.get_by_source_ref(
                MANUAL_IMPORT_SOURCE_NAME, normalized_source_ref
            )
        else:
            matches = self.repo.get_by_dedup_fingerprint(
                MANUAL_IMPORT_SOURCE_NAME, fingerprint
            )
            if len(matches) > 1:
                return (
                    ImportRowOutcome.NEEDS_REVIEW,
                    None,
                    [],
                    "Plusieurs appels d'offres correspondent à la même empreinte sans source_reference",
                )
            if len(matches) == 1:
                if matches[0].source_reference is not None:
                    return (
                        ImportRowOutcome.NEEDS_REVIEW,
                        matches[0].id,
                        [],
                        "Une correspondance par empreinte possède déjà un source_reference distinct",
                    )
                existing = matches[0]

        if existing is None:
            return (ImportRowOutcome.CREATED, None, [], None)

        incoming_values: dict[str, object] = {
            "title": normalized_title,
            "reference_number": normalized_ref,
            "public_buyer": normalized_buyer,
            "description": payload.description,
            "category_id": payload.category_id,
            "publication_date": payload.publication_date,
            "submission_deadline": payload.submission_deadline,
            "location": payload.location,
            "estimated_budget": payload.estimated_budget,
            "currency": payload.currency,
            "source_url": payload.source_url,
            "source_reference": normalized_source_ref,
        }
        changed_fields: list[str] = []
        for field_name, _ in COLLECTOR_UPDATABLE_FIELDS:
            old_str = _serialize_field_value(getattr(existing, field_name))
            new_str = _serialize_field_value(incoming_values[field_name])
            if old_str != new_str:
                changed_fields.append(field_name)

        if changed_fields:
            return (ImportRowOutcome.UPDATED, existing.id, changed_fields, None)
        return (ImportRowOutcome.SKIPPED, existing.id, [], None)

    def _parse_rows(
        self, *, content: bytes, ext: str
    ) -> list[tuple[int, dict[str, object]]]:
        raw_table: list[list[object]]
        if ext == ".csv":
            try:
                decoded = content.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Encodage invalide : UTF-8 (avec ou sans BOM) requis",
                ) from exc
            reader = csv.reader(io.StringIO(decoded))
            raw_table = [list(row) for row in reader]
        else:
            try:
                wb = openpyxl.load_workbook(
                    io.BytesIO(content), read_only=True, data_only=True
                )
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Fichier XLSX invalide ou corrompu",
                ) from exc
            try:
                ws = wb.active
                if ws is None:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Aucune feuille trouvée dans le classeur XLSX",
                    )
                raw_table = [list(row) for row in ws.iter_rows(values_only=True)]
            finally:
                wb.close()

        if not raw_table:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Le fichier importé est vide",
            )

        headers = [
            (_clean_cell(col) or "").lower() for col in raw_table[0]
        ]
        missing = sorted(REQUIRED_IMPORT_COLUMNS - set(headers))
        if missing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Colonnes obligatoires manquantes : {', '.join(missing)}",
            )

        data_rows: list[tuple[int, dict[str, object]]] = []
        for idx, row_values in enumerate(raw_table[1:], start=2):
            if all(_clean_cell(cell) is None for cell in row_values):
                continue
            row_dict: dict[str, object] = {}
            for col_idx, col_name in enumerate(headers):
                if col_name:
                    row_dict[col_name] = (
                        row_values[col_idx] if col_idx < len(row_values) else None
                    )
            data_rows.append((idx, row_dict))
        return data_rows

    def _build_category_lookup(self) -> dict[str, Any]:
        lookup: dict[str, Any] = {}
        for cat in self.repo.list_categories():
            lookup[cat.code.strip().lower()] = cat.id
            lookup[cat.name_fr.strip().lower()] = cat.id
            lookup[cat.name_en.strip().lower()] = cat.id
        return lookup

    def _row_to_payload(
        self, raw_row: dict[str, object], category_lookup: dict[str, Any]
    ) -> CollectedTenderPayload:
        reference_number = _clean_cell(raw_row.get("reference_number"))
        title = _clean_cell(raw_row.get("title"))
        public_buyer = _clean_cell(raw_row.get("public_buyer"))

        if not reference_number:
            raise ValueError("reference_number obligatoire")
        if not title:
            raise ValueError("title obligatoire")
        if not public_buyer:
            raise ValueError("public_buyer obligatoire")

        raw_category = _clean_cell(raw_row.get("category"))
        category_id = None
        if raw_category is not None:
            category_id = category_lookup.get(raw_category.lower())
            if category_id is None:
                raise ValueError(f"Catégorie inconnue : {raw_category}")

        publication_date = parse_import_date(raw_row.get("publication_date"))
        submission_deadline = parse_import_date(raw_row.get("submission_deadline"))
        estimated_budget = parse_import_budget(raw_row.get("estimated_budget"))
        currency = _clean_cell(raw_row.get("currency")) or "TND"

        return CollectedTenderPayload(
            reference_number=reference_number,
            title=title,
            public_buyer=public_buyer,
            description=_clean_cell(raw_row.get("description")),
            category_id=category_id,
            publication_date=publication_date,
            submission_deadline=submission_deadline,
            location=_clean_cell(raw_row.get("location")),
            estimated_budget=estimated_budget,
            currency=currency,
            source_reference=_clean_cell(raw_row.get("source_reference")),
            source_url=_clean_cell(raw_row.get("source_url")),
        )

    @staticmethod
    def _format_error(exc: Exception) -> str:
        if isinstance(exc, ValidationError):
            errors = exc.errors()
            if errors:
                first = errors[0]
                loc = ".".join(str(part) for part in first.get("loc", []))
                msg = str(first.get("msg", "Données invalides"))
                return f"{loc}: {msg}" if loc else msg
        return str(exc)
