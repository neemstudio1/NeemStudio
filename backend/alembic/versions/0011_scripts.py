"""Scripts : une ligne par version proposée d'un projet, et ses répliques dans l'ordre.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-24 00:40:18.883742
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "scripts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("summary", sa.String(length=300), nullable=True),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("is_selected", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("prompt_version", sa.String(length=20), nullable=True),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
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
            "kind IN ('monologue', 'dialogue', 'interview', 'scenes', 'voice', 'voiceover')",
            name=op.f("ck_scripts_kind"),
        ),
        sa.CheckConstraint(
            "source IN ('generated', 'rewrite', 'manual')", name=op.f("ck_scripts_source")
        ),
        sa.CheckConstraint("version_no >= 1", name=op.f("ck_scripts_version_no_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_scripts_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_scripts_job_id_jobs"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_scripts_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_scripts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scripts")),
        sa.UniqueConstraint("project_id", "version_no", name=op.f("uq_scripts_project_id")),
    )
    op.create_index(op.f("ix_scripts_created_by"), "scripts", ["created_by"], unique=False)
    op.create_index(op.f("ix_scripts_job_id"), "scripts", ["job_id"], unique=False)
    op.create_index(op.f("ix_scripts_workspace_id"), "scripts", ["workspace_id"], unique=False)
    op.create_index(
        "uq_scripts_project_id_selected",
        "scripts",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("is_selected"),
    )
    op.create_table(
        "script_beats",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("script_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("beat_key", sa.String(length=40), nullable=False),
        sa.Column("speaker_role", sa.String(length=20), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("direction", sa.String(length=300), nullable=True),
        sa.CheckConstraint("position >= 0", name=op.f("ck_script_beats_position_positive")),
        sa.ForeignKeyConstraint(
            ["script_id"],
            ["scripts.id"],
            name=op.f("fk_script_beats_script_id_scripts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_script_beats")),
        sa.UniqueConstraint("script_id", "position", name=op.f("uq_script_beats_script_id")),
    )
    op.execute("ALTER TABLE scripts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE script_beats ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("script_beats")
    op.drop_index(
        "uq_scripts_project_id_selected",
        table_name="scripts",
        postgresql_where=sa.text("is_selected"),
    )
    op.drop_index(op.f("ix_scripts_workspace_id"), table_name="scripts")
    op.drop_index(op.f("ix_scripts_job_id"), table_name="scripts")
    op.drop_index(op.f("ix_scripts_created_by"), table_name="scripts")
    op.drop_table("scripts")
