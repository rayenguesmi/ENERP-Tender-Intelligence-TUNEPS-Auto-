"""ENERP phase 1 foundation models and RBAC

Revision ID: a1b2c3d4e5f6
Revises: fe56fa70289e
Create Date: 2026-12-09 16:10:00.000000

"""
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "a1b2c3d4e5f6"
down_revision = "fe56fa70289e"
branch_labels = None
depends_on = None

DEFAULT_ROLES_SEED = (
    (
        "administrator",
        "Administrateur",
        "Administrator",
        "مدير النظام",
        "Accès complet à la plateforme, aux utilisateurs et aux paramètres.",
    ),
    (
        "commercial_manager",
        "Responsable Commercial",
        "Commercial Manager",
        "مسؤول تجاري",
        "Gestion des opportunités, qualification commerciale et suivi client.",
    ),
    (
        "technical_manager",
        "Responsable Technique",
        "Technical Manager",
        "مسؤول تقني",
        "Analyse technique des cahiers des charges, équipements et conformité.",
    ),
    (
        "management",
        "Direction",
        "Management",
        "الإدارة",
        "Supervision exécutive, validation des décisions et rapports.",
    ),
    (
        "read_only",
        "Lecteur",
        "Read-only User",
        "مستخدم للقراءة فقط",
        "Consultation des appels d'offres et des rapports sans modification.",
    ),
)


def upgrade():
    op.create_table(
        "role",
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=50), nullable=False),
        sa.Column("label_fr", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column("label_en", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column("label_ar", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column("description", sqlmodel.sql.sqltypes.AutoString(length=255), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_role_name"), "role", ["name"], unique=True)

    op.add_column("user", sa.Column("role_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_user_role_id"), "user", ["role_id"], unique=False)
    op.create_foreign_key(
        "fk_user_role_id_role",
        "user",
        "role",
        ["role_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # Idempotently seed default RBAC roles and safely assign roles to existing users
    role_table = sa.table(
        "role",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("label_fr", sa.String()),
        sa.column("label_en", sa.String()),
        sa.column("label_ar", sa.String()),
        sa.column("description", sa.String()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(UTC)
    for name, label_fr, label_en, label_ar, description in DEFAULT_ROLES_SEED:
        op.execute(
            postgresql.insert(role_table)
            .values(
                id=uuid.uuid4(),
                name=name,
                label_fr=label_fr,
                label_en=label_en,
                label_ar=label_ar,
                description=description,
                created_at=now,
            )
            .on_conflict_do_nothing(index_elements=["name"])
        )

    op.execute(
        sa.text(
            'UPDATE "user" SET role_id = (SELECT id FROM role WHERE name = \'administrator\' LIMIT 1) '
            "WHERE is_superuser = true AND role_id IS NULL"
        )
    )
    op.execute(
        sa.text(
            'UPDATE "user" SET role_id = (SELECT id FROM role WHERE name = \'read_only\' LIMIT 1) '
            "WHERE is_superuser = false AND role_id IS NULL"
        )
    )

    op.create_table(
        "tender_category",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("name_fr", sqlmodel.sql.sqltypes.AutoString(length=150), nullable=False),
        sa.Column("name_en", sqlmodel.sql.sqltypes.AutoString(length=150), nullable=False),
        sa.Column("name_ar", sqlmodel.sql.sqltypes.AutoString(length=150), nullable=False),
        sa.Column("description", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
        sa.Column("keywords", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_tender_category_code"), "tender_category", ["code"], unique=True)

    op.create_table(
        "collection_run",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_name", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("status", sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenders_found", sa.Integer(), nullable=False),
        sa.Column("tenders_created", sa.Integer(), nullable=False),
        sa.Column("tenders_updated", sa.Integer(), nullable=False),
        sa.Column("tenders_skipped", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_collection_run_source_name"), "collection_run", ["source_name"], unique=False)
    op.create_index(op.f("ix_collection_run_started_at"), "collection_run", ["started_at"], unique=False)
    op.create_index(op.f("ix_collection_run_status"), "collection_run", ["status"], unique=False)

    op.create_table(
        "tender",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=False),
        sa.Column("reference_number", sqlmodel.sql.sqltypes.AutoString(length=128), nullable=False),
        sa.Column("public_buyer", sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("publication_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submission_deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("location", sqlmodel.sql.sqltypes.AutoString(length=150), nullable=True),
        sa.Column("estimated_budget", sa.Numeric(precision=16, scale=3), nullable=True),
        sa.Column("currency", sqlmodel.sql.sqltypes.AutoString(length=10), nullable=False),
        sa.Column("source_name", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("source_url", sqlmodel.sql.sqltypes.AutoString(length=1024), nullable=True),
        sa.Column("source_reference", sqlmodel.sql.sqltypes.AutoString(length=255), nullable=True),
        sa.Column("dedup_fingerprint", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("status", sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("last_collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["category_id"], ["tender_category.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_name", "source_reference", name="uq_tender_source_name_reference"),
    )
    op.create_index(op.f("ix_tender_category_id"), "tender", ["category_id"], unique=False)
    op.create_index(op.f("ix_tender_created_at"), "tender", ["created_at"], unique=False)
    op.create_index(op.f("ix_tender_dedup_fingerprint"), "tender", ["dedup_fingerprint"], unique=False)
    op.create_index(op.f("ix_tender_is_demo"), "tender", ["is_demo"], unique=False)
    op.create_index(op.f("ix_tender_location"), "tender", ["location"], unique=False)
    op.create_index(op.f("ix_tender_public_buyer"), "tender", ["public_buyer"], unique=False)
    op.create_index(op.f("ix_tender_publication_date"), "tender", ["publication_date"], unique=False)
    op.create_index(op.f("ix_tender_reference_number"), "tender", ["reference_number"], unique=False)
    op.create_index(op.f("ix_tender_source_name"), "tender", ["source_name"], unique=False)
    op.create_index(op.f("ix_tender_source_reference"), "tender", ["source_reference"], unique=False)
    op.create_index(op.f("ix_tender_status"), "tender", ["status"], unique=False)
    op.create_index(op.f("ix_tender_submission_deadline"), "tender", ["submission_deadline"], unique=False)
    op.create_index(op.f("ix_tender_title"), "tender", ["title"], unique=False)

    op.create_table(
        "tender_document",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tender_id", sa.Uuid(), nullable=False),
        sa.Column("file_name", sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
        sa.Column("document_type", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("source_url", sqlmodel.sql.sqltypes.AutoString(length=1024), nullable=True),
        sa.Column("local_path", sqlmodel.sql.sqltypes.AutoString(length=1024), nullable=True),
        sa.Column("mime_type", sqlmodel.sql.sqltypes.AutoString(length=128), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=True),
        sa.Column("checksum_sha256", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("downloaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tender_id"], ["tender.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_tender_document_checksum_sha256"), "tender_document", ["checksum_sha256"], unique=False)
    op.create_index(op.f("ix_tender_document_tender_id"), "tender_document", ["tender_id"], unique=False)

    op.create_table(
        "tender_update",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tender_id", sa.Uuid(), nullable=False),
        sa.Column("collection_run_id", sa.Uuid(), nullable=True),
        sa.Column("change_type", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("field_name", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=True),
        sa.Column("old_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.Column("summary", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["collection_run_id"], ["collection_run.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tender_id"], ["tender.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_tender_update_collection_run_id"), "tender_update", ["collection_run_id"], unique=False)
    op.create_index(op.f("ix_tender_update_detected_at"), "tender_update", ["detected_at"], unique=False)
    op.create_index(op.f("ix_tender_update_tender_id"), "tender_update", ["tender_id"], unique=False)

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("action", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column("entity_type", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column("entity_id", sqlmodel.sql.sqltypes.AutoString(length=128), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("ip_address", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_audit_log_action"), "audit_log", ["action"], unique=False)
    op.create_index(op.f("ix_audit_log_actor_user_id"), "audit_log", ["actor_user_id"], unique=False)
    op.create_index(op.f("ix_audit_log_created_at"), "audit_log", ["created_at"], unique=False)
    op.create_index(op.f("ix_audit_log_entity_id"), "audit_log", ["entity_id"], unique=False)
    op.create_index(op.f("ix_audit_log_entity_type"), "audit_log", ["entity_type"], unique=False)


def downgrade():
    op.drop_index(op.f("ix_audit_log_entity_type"), table_name="audit_log")
    op.drop_index(op.f("ix_audit_log_entity_id"), table_name="audit_log")
    op.drop_index(op.f("ix_audit_log_created_at"), table_name="audit_log")
    op.drop_index(op.f("ix_audit_log_actor_user_id"), table_name="audit_log")
    op.drop_index(op.f("ix_audit_log_action"), table_name="audit_log")
    op.drop_table("audit_log")

    op.drop_index(op.f("ix_tender_update_tender_id"), table_name="tender_update")
    op.drop_index(op.f("ix_tender_update_detected_at"), table_name="tender_update")
    op.drop_index(op.f("ix_tender_update_collection_run_id"), table_name="tender_update")
    op.drop_table("tender_update")

    op.drop_index(op.f("ix_tender_document_tender_id"), table_name="tender_document")
    op.drop_index(op.f("ix_tender_document_checksum_sha256"), table_name="tender_document")
    op.drop_table("tender_document")

    op.drop_index(op.f("ix_tender_title"), table_name="tender")
    op.drop_index(op.f("ix_tender_submission_deadline"), table_name="tender")
    op.drop_index(op.f("ix_tender_status"), table_name="tender")
    op.drop_index(op.f("ix_tender_source_reference"), table_name="tender")
    op.drop_index(op.f("ix_tender_source_name"), table_name="tender")
    op.drop_index(op.f("ix_tender_reference_number"), table_name="tender")
    op.drop_index(op.f("ix_tender_publication_date"), table_name="tender")
    op.drop_index(op.f("ix_tender_public_buyer"), table_name="tender")
    op.drop_index(op.f("ix_tender_location"), table_name="tender")
    op.drop_index(op.f("ix_tender_is_demo"), table_name="tender")
    op.drop_index(op.f("ix_tender_dedup_fingerprint"), table_name="tender")
    op.drop_index(op.f("ix_tender_created_at"), table_name="tender")
    op.drop_index(op.f("ix_tender_category_id"), table_name="tender")
    op.drop_table("tender")

    op.drop_index(op.f("ix_collection_run_status"), table_name="collection_run")
    op.drop_index(op.f("ix_collection_run_started_at"), table_name="collection_run")
    op.drop_index(op.f("ix_collection_run_source_name"), table_name="collection_run")
    op.drop_table("collection_run")

    op.drop_index(op.f("ix_tender_category_code"), table_name="tender_category")
    op.drop_table("tender_category")

    op.drop_constraint("fk_user_role_id_role", "user", type_="foreignkey")
    op.drop_index(op.f("ix_user_role_id"), table_name="user")
    op.drop_column("user", "role_id")

    op.drop_index(op.f("ix_role_name"), table_name="role")
    op.drop_table("role")
