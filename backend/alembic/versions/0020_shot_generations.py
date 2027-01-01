"""Génération : les essais de vidéo de chaque plan (table shot_generations).

Revision ID: 0020
Revises: 0019
Create Date: 2027-01-01 15:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "shot_generations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("shot_id", sa.Uuid(), nullable=False),
        sa.Column("attempt", sa.SmallInteger(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("voice_media_id", sa.Uuid(), nullable=True),
        sa.Column("video_media_id", sa.Uuid(), nullable=True),
        sa.Column("is_selected", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("attempt > 0", name=op.f("ck_shot_generations_attempt_positive")),
        sa.ForeignKeyConstraint(
            ["shot_id"],
            ["shots.id"],
            name=op.f("fk_shot_generations_shot_id_shots"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_shot_generations_job_id_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["voice_media_id"],
            ["media.id"],
            name=op.f("fk_shot_generations_voice_media_id_media"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["video_media_id"],
            ["media.id"],
            name=op.f("fk_shot_generations_video_media_id_media"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shot_generations")),
        sa.UniqueConstraint("shot_id", "attempt", name=op.f("uq_shot_generations_shot_id")),
        sa.UniqueConstraint("job_id", name=op.f("uq_shot_generations_job_id")),
    )
    op.create_index(
        op.f("ix_shot_generations_voice_media_id"), "shot_generations", ["voice_media_id"]
    )
    op.create_index(
        op.f("ix_shot_generations_video_media_id"), "shot_generations", ["video_media_id"]
    )
    op.create_index(
        "uq_shot_generations_shot_id_selected",
        "shot_generations",
        ["shot_id"],
        unique=True,
        postgresql_where=sa.text("is_selected"),
    )
    # Lue et écrite par l'API seulement, jamais par le navigateur.
    op.execute("ALTER TABLE shot_generations ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("shot_generations")
