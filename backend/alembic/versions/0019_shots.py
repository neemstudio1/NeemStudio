"""Storyboard : les plans d'un projet (table shots).

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-31 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "shots",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("beat_id", sa.Uuid(), nullable=False),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("duration_s", sa.SmallInteger(), nullable=False),
        sa.Column("camera", sa.String(length=120), nullable=False),
        sa.Column("angle", sa.String(length=12), server_default="eye_level", nullable=False),
        sa.Column(
            "characters",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("shows_product", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "angle IN ('high', 'low', 'travelling', 'eye_level')", name=op.f("ck_shots_angle")
        ),
        sa.CheckConstraint("position >= 0", name=op.f("ck_shots_position_positive")),
        sa.CheckConstraint("duration_s > 0", name=op.f("ck_shots_duration_positive")),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_shots_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["beat_id"],
            ["script_beats.id"],
            name=op.f("fk_shots_beat_id_script_beats"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["ai_models.id"],
            name=op.f("fk_shots_model_id_ai_models"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shots")),
        sa.UniqueConstraint("project_id", "position", name=op.f("uq_shots_project_id")),
    )
    op.create_index(op.f("ix_shots_beat_id"), "shots", ["beat_id"])
    op.create_index(op.f("ix_shots_model_id"), "shots", ["model_id"])
    # Lue et écrite par l'API seulement, jamais par le navigateur.
    op.execute("ALTER TABLE shots ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("shots")
