"""add tender_category_link table

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-18 10:52:00.000000

"""

import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

# revision identifiers, used by Alembic.
revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tender_category_link",
        sa.Column("tender_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column(
            "source",
            sqlmodel.sql.sqltypes.AutoString(length=16),
            nullable=False,
            server_default="rule",
        ),
        sa.Column("matched_keywords", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["category_id"], ["tender_category.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tender_id"], ["tender.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("tender_id", "category_id"),
    )
    op.create_index(
        "ix_tender_category_link_category_tender",
        "tender_category_link",
        ["category_id", "tender_id"],
        unique=False,
    )
    op.execute(
        sa.text(
            """
            INSERT INTO tender_category_link (
                tender_id, category_id, source, matched_keywords, created_at
            )
            SELECT
                id,
                category_id,
                'rule',
                '[]'::json,
                COALESCE(created_at, now())
            FROM tender
            WHERE category_id IS NOT NULL
            ON CONFLICT (tender_id, category_id) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    op.drop_index(
        "ix_tender_category_link_category_tender",
        table_name="tender_category_link",
    )
    op.drop_table("tender_category_link")
