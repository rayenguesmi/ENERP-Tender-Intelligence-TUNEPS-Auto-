"""add search_profile table

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-14 13:40:00.000000

"""

import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

# revision identifiers, used by Alembic.
revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "search_profile",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "name", sqlmodel.sql.sqltypes.AutoString(length=120), nullable=False
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("keywords_fr", sa.JSON(), nullable=False),
        sa.Column("keywords_ar", sa.JSON(), nullable=False),
        sa.Column("keywords_en", sa.JSON(), nullable=False),
        sa.Column("category_codes", sa.JSON(), nullable=False),
        sa.Column("buyers_include", sa.JSON(), nullable=False),
        sa.Column("buyers_exclude", sa.JSON(), nullable=False),
        sa.Column("locations", sa.JSON(), nullable=False),
        sa.Column("pub_date_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pub_date_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("open_only", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_search_profile_is_active"),
        "search_profile",
        ["is_active"],
        unique=False,
    )
    op.create_index(
        op.f("ix_search_profile_is_default"),
        "search_profile",
        ["is_default"],
        unique=False,
    )
    op.create_index(
        op.f("ix_search_profile_name"),
        "search_profile",
        ["name"],
        unique=True,
    )
    op.create_index(
        "uq_search_profile_single_default",
        "search_profile",
        ["is_default"],
        unique=True,
        postgresql_where=sa.text("is_default IS TRUE"),
    )


def downgrade() -> None:
    op.drop_index("uq_search_profile_single_default", table_name="search_profile")
    op.drop_index(op.f("ix_search_profile_name"), table_name="search_profile")
    op.drop_index(op.f("ix_search_profile_is_default"), table_name="search_profile")
    op.drop_index(op.f("ix_search_profile_is_active"), table_name="search_profile")
    op.drop_table("search_profile")
