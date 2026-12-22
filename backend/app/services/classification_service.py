import uuid

from sqlmodel import Session, col, select

from app.models import Tender, TenderCategory, TenderCategoryLink, get_datetime_utc
from app.schemas.search_profile import normalize_keyword


def _contains_arabic(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" for ch in text)


def match_categories_for_text(
    *,
    categories: list[TenderCategory],
    title: str,
    description: str | None = None,
) -> list[tuple[TenderCategory, list[str]]]:
    """Match active TenderCategory rules against normalized title + description."""
    raw_text = f"{title} {description or ''}"
    hay_latin = normalize_keyword(raw_text, is_arabic=False)
    hay_ar = normalize_keyword(raw_text, is_arabic=True)

    matches: list[tuple[TenderCategory, list[str]]] = []
    for category in sorted(categories, key=lambda c: c.code):
        if category.code == "other" or not category.is_active:
            continue
        matched_kws: list[str] = []
        for kw in category.keywords:
            is_ar = _contains_arabic(kw)
            norm_kw = normalize_keyword(kw, is_arabic=is_ar)
            if not norm_kw:
                continue
            haystack = hay_ar if is_ar else hay_latin
            if norm_kw in haystack and norm_kw not in matched_kws:
                matched_kws.append(norm_kw)
        if matched_kws:
            matches.append((category, matched_kws))
    return matches


class ClassificationService:
    """Single entry point for rule-based multi-category tender classification."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def reclassify_tender(
        self,
        tender: Tender,
        *,
        categories: list[TenderCategory] | None = None,
        commit: bool = False,
    ) -> list[uuid.UUID]:
        """Recompute rule-based category links for a tender while preserving manual links.

        Rule: Tender.category_id is always set to the first linked category ordered
        deterministically by TenderCategory.code ASC, or None if uncategorized.
        """
        active_categories = (
            categories
            if categories is not None
            else list(
                self.session.exec(
                    select(TenderCategory)
                    .where(col(TenderCategory.is_active).is_(True))
                    .order_by(col(TenderCategory.code).asc())
                ).all()
            )
        )
        cat_by_id = {c.id: c for c in active_categories}

        existing_links = list(
            self.session.exec(
                select(TenderCategoryLink).where(
                    TenderCategoryLink.tender_id == tender.id
                )
            ).all()
        )
        manual_cat_ids = {
            link.category_id
            for link in existing_links
            if link.source == "manual"
        }

        for link in existing_links:
            if link.source != "manual":
                self.session.delete(link)
        self.session.flush()

        matches = match_categories_for_text(
            categories=active_categories,
            title=tender.title,
            description=tender.description,
        )
        now = get_datetime_utc()
        for category, matched_kws in matches:
            if category.id in manual_cat_ids:
                continue
            self.session.add(
                TenderCategoryLink(
                    tender_id=tender.id,
                    category_id=category.id,
                    source="rule",
                    matched_keywords=matched_kws,
                    created_at=now,
                )
            )
        self.session.flush()

        all_cat_ids = sorted(
            manual_cat_ids | {cat.id for cat, _ in matches},
            key=lambda cid: cat_by_id[cid].code if cid in cat_by_id else str(cid),
        )
        tender.category_id = all_cat_ids[0] if all_cat_ids else None
        self.session.add(tender)
        if commit:
            self.session.commit()
            self.session.refresh(tender)
        return all_cat_ids

    def reclassify_all(self, *, source_name: str | None = None) -> dict[str, int]:
        """Idempotently reclassify existing tenders (preserving manual links)."""
        categories = list(
            self.session.exec(
                select(TenderCategory)
                .where(col(TenderCategory.is_active).is_(True))
                .order_by(col(TenderCategory.code).asc())
            ).all()
        )
        stmt = select(Tender)
        if source_name:
            stmt = stmt.where(col(Tender.source_name) == source_name.strip().lower())
        tenders = list(self.session.exec(stmt).all())
        classified = 0
        uncategorized = 0
        for tender in tenders:
            ids = self.reclassify_tender(tender, categories=categories, commit=False)
            if ids:
                classified += 1
            else:
                uncategorized += 1
        self.session.commit()
        return {
            "total": len(tenders),
            "classified": classified,
            "uncategorized": uncategorized,
        }
