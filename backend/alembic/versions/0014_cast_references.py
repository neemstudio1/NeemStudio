"""Casting et références : project_talents (classe d'association Project — Talent, avec le
rôle), media_references (images de référence du projet), et les prompts des étapes Casting et
Références dans studios (remplis par le seed du catalogue).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-25 23:41:49.404058
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "media_references",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("media_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=15), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('product', 'talent_product', 'set')", name=op.f("ck_media_references_kind")
        ),
        sa.CheckConstraint("position >= 0", name=op.f("ck_media_references_position_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_media_references_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["media_id"],
            ["media.id"],
            name=op.f("fk_media_references_media_id_media"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_media_references_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_media_references")),
        sa.UniqueConstraint(
            "project_id", "kind", "position", name="uq_media_references_project_kind_position"
        ),
        sa.UniqueConstraint("project_id", "media_id", name="uq_media_references_project_media"),
    )
    op.create_index(
        op.f("ix_media_references_created_by"), "media_references", ["created_by"], unique=False
    )
    op.create_index(
        op.f("ix_media_references_project_id"), "media_references", ["project_id"], unique=False
    )
    op.create_table(
        "project_talents",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("role_key", sa.String(length=20), nullable=False),
        sa.Column("talent_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_talents_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["talent_id"],
            ["talents.id"],
            name=op.f("fk_project_talents_talent_id_talents"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("project_id", "role_key", name=op.f("pk_project_talents")),
        sa.UniqueConstraint("project_id", "talent_id", name=op.f("uq_project_talents_project_id")),
    )
    op.create_index(
        op.f("ix_project_talents_talent_id"), "project_talents", ["talent_id"], unique=False
    )
    op.add_column("studios", sa.Column("casting_prompt", sa.Text(), nullable=True))
    op.add_column("studios", sa.Column("references_prompt", sa.Text(), nullable=True))
    # Comme les autres tables : aucun accès par l'API publique de Supabase, seulement par l'API.
    op.execute("ALTER TABLE project_talents ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE media_references ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_column("studios", "references_prompt")
    op.drop_column("studios", "casting_prompt")
    op.drop_index(op.f("ix_project_talents_talent_id"), table_name="project_talents")
    op.drop_table("project_talents")
    op.drop_index(op.f("ix_media_references_project_id"), table_name="media_references")
    op.drop_index(op.f("ix_media_references_created_by"), table_name="media_references")
    op.drop_table("media_references")
