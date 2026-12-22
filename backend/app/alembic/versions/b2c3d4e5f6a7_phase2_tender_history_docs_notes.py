"""Phase 2 tender technical notes, history user tracking, and document storage metadata

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-10 09:22:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

# revision identifiers, used by Alembic.
revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tender", sa.Column("technical_notes", sa.Text(), nullable=True))

    op.add_column(
        "tender_update",
        sa.Column("changed_by_user_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "tender_update",
        sa.Column(
            "changed_by_email",
            sqlmodel.sql.sqltypes.AutoString(length=255),
            nullable=True,
        ),
    )
    op.create_index(
        op.f("ix_tender_update_changed_by_user_id"),
        "tender_update",
        ["changed_by_user_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_tender_update_changed_by_user_id_user",
        "tender_update",
        "user",
        ["changed_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column(
        "tender_document",
        sa.Column("uploaded_by_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "tender_document",
        sa.Column(
            "storage_backend",
            sqlmodel.sql.sqltypes.AutoString(length=32),
            nullable=False,
            server_default="local",
        ),
    )
    op.create_index(
        op.f("ix_tender_document_uploaded_by_id"),
        "tender_document",
        ["uploaded_by_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_tender_document_uploaded_by_id_user",
        "tender_document",
        "user",
        ["uploaded_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.alter_column("tender_document", "storage_backend", server_default=None)


def downgrade():
    op.drop_constraint(
        "fk_tender_document_uploaded_by_id_user",
        "tender_document",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_tender_document_uploaded_by_id"), table_name="tender_document")
    op.drop_column("tender_document", "storage_backend")
    op.drop_column("tender_document", "uploaded_by_id")

    op.drop_constraint(
        "fk_tender_update_changed_by_user_id_user",
        "tender_update",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_tender_update_changed_by_user_id"), table_name="tender_update")
    op.drop_column("tender_update", "changed_by_email")
    op.drop_column("tender_update", "changed_by_user_id")

    op.drop_column("tender", "technical_notes")
