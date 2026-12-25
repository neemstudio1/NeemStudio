"""Talents (personnages réutilisables) ; media : fichiers NEEM sans espace (source system),
rattachés à un talent (talent_id, talent_slot).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-25 11:11:16.586837
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "talents",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("age", sa.SmallInteger(), nullable=False),
        sa.Column("city", sa.String(length=80), nullable=False),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.Column("role_label", sa.String(length=80), nullable=False),
        sa.Column("style", sa.String(length=200), nullable=False),
        sa.Column("personality", sa.String(length=200), nullable=False),
        sa.Column("languages", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("tags", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("identity_prompt", sa.Text(), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("voice_provider", sa.String(length=40), nullable=True),
        sa.Column("voice_id", sa.String(length=80), nullable=True),
        sa.Column("voice_label", sa.String(length=60), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("country ~ '^[A-Z]{2}$'", name=op.f("ck_talents_country_iso")),
        sa.CheckConstraint(
            "tags <@ ARRAY['ugc', 'beauty', 'podcast', 'interview', 'drama', 'family', 'skit',"
            " 'tech', 'b2b', 'fashion']::text[]",
            name=op.f("ck_talents_tags"),
        ),
        sa.CheckConstraint("age BETWEEN 16 AND 99", name=op.f("ck_talents_age_range")),
        sa.CheckConstraint(
            "cardinality(languages) > 0", name=op.f("ck_talents_languages_not_empty")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_talents_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_talents_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_talents")),
    )
    op.create_index(op.f("ix_talents_created_by"), "talents", ["created_by"], unique=False)
    op.create_index(op.f("ix_talents_workspace_id"), "talents", ["workspace_id"], unique=False)
    op.add_column("media", sa.Column("talent_id", sa.Uuid(), nullable=True))
    op.add_column("media", sa.Column("talent_slot", sa.String(length=15), nullable=True))
    op.alter_column("media", "workspace_id", existing_type=sa.UUID(), nullable=True)
    op.create_unique_constraint(op.f("uq_media_talent_id"), "media", ["talent_id", "talent_slot"])
    op.create_foreign_key(
        op.f("fk_media_talent_id_talents"),
        "media",
        "talents",
        ["talent_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # Contraintes CHECK de media (non détectées par autogenerate).
    op.drop_constraint(op.f("ck_media_source"), "media", type_="check")
    op.create_check_constraint(
        op.f("ck_media_source"), "media", "source IN ('upload', 'generated', 'import', 'system')"
    )
    op.create_check_constraint(
        op.f("ck_media_workspace_or_system"),
        "media",
        "workspace_id IS NOT NULL OR source = 'system'",
    )
    op.create_check_constraint(
        op.f("ck_media_talent_slot"),
        "media",
        "talent_slot IN ('portrait', 'face', 'three_quarter', 'profile', 'full_body',"
        " 'expression_1', 'expression_2', 'expression_3', 'expression_4', 'expression_5',"
        " 'expression_6', 'voice_sample')",
    )
    op.create_check_constraint(
        op.f("ck_media_talent_slot_pair"), "media", "(talent_id IS NULL) = (talent_slot IS NULL)"
    )
    op.execute("ALTER TABLE talents ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    # Les fichiers NEEM (sans espace) n'existaient pas avant : ils disparaissent.
    op.execute("DELETE FROM media WHERE workspace_id IS NULL")
    op.drop_constraint(op.f("ck_media_talent_slot_pair"), "media", type_="check")
    op.drop_constraint(op.f("ck_media_talent_slot"), "media", type_="check")
    op.drop_constraint(op.f("ck_media_workspace_or_system"), "media", type_="check")
    op.drop_constraint(op.f("ck_media_source"), "media", type_="check")
    op.create_check_constraint(
        op.f("ck_media_source"), "media", "source IN ('upload', 'generated', 'import')"
    )
    op.drop_constraint(op.f("fk_media_talent_id_talents"), "media", type_="foreignkey")
    op.drop_constraint(op.f("uq_media_talent_id"), "media", type_="unique")
    op.alter_column("media", "workspace_id", existing_type=sa.UUID(), nullable=False)
    op.drop_column("media", "talent_slot")
    op.drop_column("media", "talent_id")
    op.drop_index(op.f("ix_talents_workspace_id"), table_name="talents")
    op.drop_index(op.f("ix_talents_created_by"), table_name="talents")
    op.drop_table("talents")
