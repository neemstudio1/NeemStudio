"""Projets : étapes (moteur de workflow) et instantanés.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-19 23:05:15.984144
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("studio_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("current_step", sa.String(length=10), nullable=False),
        sa.Column("ratio", sa.String(length=5), server_default="9:16", nullable=False),
        sa.Column("target_duration_s", sa.Integer(), nullable=True),
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("cover_media_id", sa.Uuid(), nullable=True),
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
        sa.CheckConstraint(
            "current_step IN ('product', 'script', 'cast', 'refs', 'board', 'gen', 'preview')",
            name=op.f("ck_projects_current_step"),
        ),
        sa.CheckConstraint(
            "ratio IN ('9:16', '1:1', '4:5', '16:9')", name=op.f("ck_projects_ratio")
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'in_progress', 'generating', 'ready', 'exported', 'archived')",
            name=op.f("ck_projects_status"),
        ),
        sa.CheckConstraint(
            "target_duration_s > 0", name=op.f("ck_projects_target_duration_positive")
        ),
        sa.CheckConstraint("version >= 0", name=op.f("ck_projects_version_positive")),
        sa.ForeignKeyConstraint(
            ["cover_media_id"],
            ["media.id"],
            name=op.f("fk_projects_cover_media_id_media"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_projects_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["studio_id"],
            ["studios.id"],
            name=op.f("fk_projects_studio_id_studios"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_projects_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
    )
    op.create_index(
        op.f("ix_projects_cover_media_id"), "projects", ["cover_media_id"], unique=False
    )
    op.create_index(op.f("ix_projects_created_by"), "projects", ["created_by"], unique=False)
    op.create_index(op.f("ix_projects_studio_id"), "projects", ["studio_id"], unique=False)
    op.create_index(
        "ix_projects_workspace_id_updated_at",
        "projects",
        ["workspace_id", "updated_at"],
        unique=False,
    )
    op.create_table(
        "project_steps",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("step", sa.String(length=10), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="todo", nullable=False),
        sa.Column(
            "data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("validated_by", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'done') = (validated_at IS NOT NULL)",
            name=op.f("ck_project_steps_done_validated_at"),
        ),
        sa.CheckConstraint("status IN ('todo', 'done')", name=op.f("ck_project_steps_status")),
        sa.CheckConstraint(
            "step IN ('product', 'script', 'cast', 'refs', 'board', 'gen', 'preview')",
            name=op.f("ck_project_steps_step"),
        ),
        sa.CheckConstraint("position >= 0", name=op.f("ck_project_steps_position_positive")),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_steps_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["validated_by"],
            ["users.id"],
            name=op.f("fk_project_steps_validated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("project_id", "step", name=op.f("pk_project_steps")),
        sa.UniqueConstraint("project_id", "position", name=op.f("uq_project_steps_project_id")),
    )
    op.create_index(
        op.f("ix_project_steps_validated_by"), "project_steps", ["validated_by"], unique=False
    )
    op.create_table(
        "project_versions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=20), nullable=False),
        sa.Column("step", sa.String(length=10), nullable=True),
        sa.Column("snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reason IN ('step_validated', 'restored')", name=op.f("ck_project_versions_reason")
        ),
        sa.CheckConstraint(
            "step IN ('product', 'script', 'cast', 'refs', 'board', 'gen', 'preview')",
            name=op.f("ck_project_versions_step"),
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_project_versions_version_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_project_versions_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_versions_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_versions")),
        sa.UniqueConstraint("project_id", "version", name=op.f("uq_project_versions_project_id")),
    )
    op.create_index(
        op.f("ix_project_versions_created_by"), "project_versions", ["created_by"], unique=False
    )
    for table in ("projects", "project_steps", "project_versions"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index(op.f("ix_project_versions_created_by"), table_name="project_versions")
    op.drop_table("project_versions")
    op.drop_index(op.f("ix_project_steps_validated_by"), table_name="project_steps")
    op.drop_table("project_steps")
    op.drop_index("ix_projects_workspace_id_updated_at", table_name="projects")
    op.drop_index(op.f("ix_projects_studio_id"), table_name="projects")
    op.drop_index(op.f("ix_projects_created_by"), table_name="projects")
    op.drop_index(op.f("ix_projects_cover_media_id"), table_name="projects")
    op.drop_table("projects")
