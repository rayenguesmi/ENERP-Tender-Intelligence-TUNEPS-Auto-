"""Add notice_type to tender and notice_types to search_profile.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-18 16:05:00.000000

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tender",
        sa.Column(
            "notice_type",
            sa.String(length=32),
            nullable=False,
            server_default="tender",
        ),
    )
    op.create_index("ix_tender_notice_type", "tender", ["notice_type"])
    op.drop_constraint("uq_tender_source_name_reference", "tender", type_="unique")
    op.create_unique_constraint(
        "uq_tender_source_name_type_reference",
        "tender",
        ["source_name", "notice_type", "source_reference"],
    )
    op.add_column(
        "search_profile",
        sa.Column(
            "notice_types",
            sa.JSON(),
            nullable=False,
            server_default='["tender", "consultation"]',
        ),
    )


def downgrade() -> None:
    op.drop_column("search_profile", "notice_types")
    op.drop_constraint("uq_tender_source_name_type_reference", "tender", type_="unique")
    op.create_unique_constraint(
        "uq_tender_source_name_reference",
        "tender",
        ["source_name", "source_reference"],
    )
    op.drop_index("ix_tender_notice_type", table_name="tender")
    op.drop_column("tender", "notice_type")
