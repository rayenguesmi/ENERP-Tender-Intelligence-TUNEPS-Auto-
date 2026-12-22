import unicodedata
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_KEYWORDS_PER_LIST = 50
MAX_KEYWORD_LENGTH = 80
MAX_FILTER_ITEMS = 50


def normalize_keyword(raw: str, *, is_arabic: bool = False) -> str:
    """Normalize whitespace, case, and accents (Latin) or diacritics (Arabic)."""
    collapsed = " ".join(raw.strip().split())
    if not collapsed:
        return ""
    if is_arabic:
        nfkc = unicodedata.normalize("NFKC", collapsed)
        cleaned = "".join(
            ch
            for ch in nfkc
            if ch != "\u0640" and not ("\u064b" <= ch <= "\u065f" or ch == "\u0670")
        )
        return cleaned.strip()
    nfkd = unicodedata.normalize("NFKD", collapsed)
    without_accents = "".join(
        ch for ch in nfkd if not unicodedata.combining(ch)
    )
    return without_accents.casefold()


def _validate_normalized_list(
    values: list[str],
    *,
    is_arabic: bool = False,
    max_items: int = MAX_KEYWORDS_PER_LIST,
    max_length: int = MAX_KEYWORD_LENGTH,
) -> list[str]:
    if len(values) > max_items:
        raise ValueError(f"Maximum {max_items} éléments autorisés par liste")
    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        stripped = " ".join(raw.strip().split())
        if not stripped:
            continue
        if len(stripped) > max_length:
            raise ValueError(
                f"Mot-clé trop long ({len(stripped)} > {max_length} caractères)"
            )
        normalized = normalize_keyword(stripped, is_arabic=is_arabic)
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result


class SearchProfileBase(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    is_active: bool = True
    is_default: bool = False
    keywords_fr: list[str] = Field(default_factory=list)
    keywords_ar: list[str] = Field(default_factory=list)
    keywords_en: list[str] = Field(default_factory=list)
    category_codes: list[str] = Field(default_factory=list)
    buyers_include: list[str] = Field(default_factory=list)
    buyers_exclude: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    pub_date_from: datetime | None = None
    pub_date_to: datetime | None = None
    open_only: bool = True
    notice_types: list[str] = Field(default_factory=lambda: ["tender", "consultation"])
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Le nom du profil doit contenir au moins 2 caractères")
        return cleaned

    @field_validator("keywords_fr", "keywords_en")
    @classmethod
    def _validate_latin_keywords(cls, values: list[str]) -> list[str]:
        return _validate_normalized_list(values, is_arabic=False)

    @field_validator("keywords_ar")
    @classmethod
    def _validate_ar_keywords(cls, values: list[str]) -> list[str]:
        return _validate_normalized_list(values, is_arabic=True)

    @field_validator(
        "category_codes", "buyers_include", "buyers_exclude", "locations"
    )
    @classmethod
    def _validate_filter_lists(cls, values: list[str]) -> list[str]:
        return _validate_normalized_list(
            values, is_arabic=False, max_items=MAX_FILTER_ITEMS, max_length=120
        )

    @model_validator(mode="after")
    def _validate_date_range(self) -> SearchProfileBase:
        if (
            self.pub_date_from is not None
            and self.pub_date_to is not None
            and self.pub_date_to < self.pub_date_from
        ):
            raise ValueError("pub_date_to ne peut pas précéder pub_date_from")
        return self


class SearchProfileCreate(SearchProfileBase):
    pass


class SearchProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    is_active: bool | None = None
    is_default: bool | None = None
    keywords_fr: list[str] | None = None
    keywords_ar: list[str] | None = None
    keywords_en: list[str] | None = None
    category_codes: list[str] | None = None
    buyers_include: list[str] | None = None
    buyers_exclude: list[str] | None = None
    locations: list[str] | None = None
    pub_date_from: datetime | None = None
    pub_date_to: datetime | None = None
    open_only: bool | None = None
    notice_types: list[str] | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Le nom du profil doit contenir au moins 2 caractères")
        return cleaned

    @field_validator("keywords_fr", "keywords_en")
    @classmethod
    def _validate_latin_keywords(
        cls, values: list[str] | None
    ) -> list[str] | None:
        if values is None:
            return None
        return _validate_normalized_list(values, is_arabic=False)

    @field_validator("keywords_ar")
    @classmethod
    def _validate_ar_keywords(
        cls, values: list[str] | None
    ) -> list[str] | None:
        if values is None:
            return None
        return _validate_normalized_list(values, is_arabic=True)

    @field_validator(
        "category_codes", "buyers_include", "buyers_exclude", "locations"
    )
    @classmethod
    def _validate_filter_lists(
        cls, values: list[str] | None
    ) -> list[str] | None:
        if values is None:
            return None
        return _validate_normalized_list(
            values, is_arabic=False, max_items=MAX_FILTER_ITEMS, max_length=120
        )


class SearchProfilePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    is_active: bool
    is_default: bool
    keywords_fr: list[str]
    keywords_ar: list[str]
    keywords_en: list[str]
    category_codes: list[str]
    buyers_include: list[str]
    buyers_exclude: list[str]
    locations: list[str]
    pub_date_from: datetime | None = None
    pub_date_to: datetime | None = None
    open_only: bool
    notice_types: list[str] = Field(default_factory=lambda: ["tender", "consultation"])
    notes: str | None = None
    created_at: datetime
    updated_at: datetime
