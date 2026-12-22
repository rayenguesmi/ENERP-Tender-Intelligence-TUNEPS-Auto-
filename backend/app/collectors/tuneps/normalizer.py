import re
import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.collectors.tuneps.schemas import (
    TunepsConsultationDetailPayload,
    TunepsDetailPayload,
)
from app.core.config import settings
from app.models import NoticeType, TenderCategory
from app.schemas import CollectedTenderPayload

TUNIS_TZ = ZoneInfo("Africa/Tunis")
_TRAILING_ZERO_GROUPS_RE = re.compile(r"\s+000\s+000$")


def parse_tuneps_datetime(raw: str | None) -> datetime | None:
    """Parse TUNEPS timestamps in Africa/Tunis timezone and convert to UTC."""
    if not raw or not raw.strip():
        return None

    cleaned = _TRAILING_ZERO_GROUPS_RE.sub("", raw.strip())
    iso_candidate = cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned
    try:
        parsed = datetime.fromisoformat(iso_candidate)
    except ValueError as exc:
        raise ValueError(f"Format de date TUNEPS invalide : {raw}") from exc

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=TUNIS_TZ)
    return parsed.astimezone(UTC)


def match_tender_category(
    *,
    categories: list[TenderCategory],
    title: str,
    sector_labels: list[str | None],
) -> uuid.UUID | None:
    """Match a TUNEPS tender to an active ENERP TenderCategory using keywords, else None."""
    haystack = " ".join(
        [title, *(label for label in sector_labels if label)]
    ).lower()
    for category in categories:
        if category.code == "other" or not category.is_active:
            continue
        for keyword in category.keywords:
            kw = keyword.strip().lower()
            if kw and kw in haystack:
                return category.id
    return None


def _first_non_blank(*values: str | None) -> str:
    """Return the first non-empty stripped string, or empty string."""
    for value in values:
        if value and value.strip():
            return value.strip()
    return ""


def normalize_tuneps_tender(
    detail: TunepsDetailPayload,
    *,
    categories: list[TenderCategory] | None = None,
    base_url: str | None = None,
) -> CollectedTenderPayload:
    """Map a validated TUNEPS detail payload into a CollectedTenderPayload."""
    reference_number = _first_non_blank(detail.bidNo, detail.refNo)
    if not reference_number:
        raise ValueError("Référence TUNEPS manquante (bidNo/refNo)")

    title = _first_non_blank(detail.bidNmFr, detail.bidNmAr, detail.bidNmEn)
    if not title:
        raise ValueError("Titre TUNEPS manquant (bidNmFr/Ar/En)")

    public_buyer = _first_non_blank(detail.bidInstNm)
    if not public_buyer:
        raise ValueError("Acheteur public TUNEPS manquant (bidInstNm)")

    publication_date = parse_tuneps_datetime(detail.publicDt)
    submission_deadline = parse_tuneps_datetime(detail.bdRecvEndDt)

    location = _first_non_blank(detail.executionPlaceStrFr, detail.executionPlaceStrAr) or None
    currency = _first_non_blank(detail.biddingDocPriceCurr) or "TND"
    resolved_base = (base_url or settings.TUNEPS_BASE_URL).rstrip("/")
    source_url = (
        f"{resolved_base}/portail/offres/details/{detail.epBidMasterId}/{detail.bidNo}"
    )

    description_parts = [
        part.strip()
        for part in (detail.pbkStrFr, detail.bizKindStrFr, detail.bdRecvAddrsFr)
        if part and part.strip()
    ]
    description = " — ".join(description_parts) if description_parts else None

    category_id = (
        match_tender_category(
            categories=categories,
            title=title,
            sector_labels=[detail.pbkStrFr, detail.bizKindStrFr],
        )
        if categories
        else None
    )

    return CollectedTenderPayload(
        reference_number=reference_number,
        title=title,
        public_buyer=public_buyer,
        description=description,
        category_id=category_id,
        publication_date=publication_date,
        submission_deadline=submission_deadline,
        location=location,
        estimated_budget=None,
        currency=currency,
        source_reference=str(detail.epBidMasterId),
        source_url=source_url,
        notice_type=NoticeType.TENDER.value,
    )


def _clean_text(value: str | None) -> str | None:
    if not value:
        return None
    stripped = value.strip()
    return stripped or None


def normalize_tuneps_consultation(
    detail: TunepsConsultationDetailPayload,
    *,
    categories: list[TenderCategory] | None = None,
) -> CollectedTenderPayload:
    reference_number = _clean_text(detail.refNo) or _clean_text(detail.shopNo)
    if not reference_number:
        raise ValueError("Missing consultation reference_number")

    title = (
        _clean_text(detail.shopNmFr)
        or _clean_text(detail.shopNmAr)
        or _clean_text(detail.shopNmEn)
    )
    if not title:
        raise ValueError(f"Missing consultation title for {reference_number}")

    public_buyer = _clean_text(detail.instNm)
    if not public_buyer:
        raise ValueError(f"Missing public_buyer for consultation {reference_number}")

    publication_date = parse_tuneps_datetime(detail.publicDt)
    submission_deadline = parse_tuneps_datetime(detail.spRecvEndDt)
    location = _clean_text(detail.executionPlaceStrFr) or _clean_text(
        detail.executionPlaceStrAr
    )

    desc_parts: list[str] = []
    if pbk := _clean_text(detail.pbkStrFr):
        desc_parts.append(f"Secteur: {pbk}")
    if biz := _clean_text(detail.bizKindStrFr):
        desc_parts.append(f"Type: {biz}")
    if addr := _clean_text(detail.spRecvAddrsFr):
        desc_parts.append(f"Lieu de réception: {addr}")
    if pub_lbl := _clean_text(detail.publicYnStrFr):
        desc_parts.append(f"Publication: {pub_lbl}")
    description = " | ".join(desc_parts) if desc_parts else None

    source_url = (
        f"https://www.tuneps.tn/portail/consultations/consultationdetails/"
        f"{detail.spShopMasterId}/{detail.shopNo}"
    )

    category_id = (
        match_tender_category(
            categories=categories,
            title=title,
            sector_labels=[detail.pbkStrFr, detail.bizKindStrFr],
        )
        if categories
        else None
    )

    return CollectedTenderPayload(
        reference_number=reference_number,
        title=title,
        public_buyer=public_buyer,
        description=description,
        category_id=category_id,
        publication_date=publication_date,
        submission_deadline=submission_deadline,
        location=location,
        estimated_budget=None,
        currency="TND",
        source_reference=str(detail.spShopMasterId),
        source_url=source_url,
        notice_type=NoticeType.CONSULTATION.value,
    )
