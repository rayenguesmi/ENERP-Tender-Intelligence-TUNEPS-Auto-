import uuid
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, Index, Text, text
from sqlmodel import Field, SQLModel

from app.models.common import get_datetime_utc


class SearchProfile(SQLModel, table=True):
    __tablename__ = "search_profile"
    __table_args__ = (
        Index(
            "uq_search_profile_single_default",
            "is_default",
            unique=True,
            postgresql_where=text("is_default IS TRUE"),
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    name: str = Field(unique=True, index=True, max_length=120)
    is_active: bool = Field(default=True, index=True)
    is_default: bool = Field(default=False, index=True)
    keywords_fr: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    keywords_ar: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    keywords_en: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    category_codes: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    buyers_include: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    buyers_exclude: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    locations: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    pub_date_from: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True)
    )
    pub_date_to: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True)
    )
    open_only: bool = Field(default=True)
    notice_types: list[str] = Field(
        default_factory=lambda: ["tender", "consultation"],
        sa_column=Column(JSON, nullable=False),
    )
    notes: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )
    updated_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )
