"""Musiques de la bibliothèque NEEM et musiques importées (table music_tracks).

Revision ID: 0022
Revises: 0021
Create Date: 2027-01-01 22:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "music_tracks",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("media_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("mood", sa.String(length=20), nullable=True),
        sa.Column("license", sa.String(length=300), nullable=True),
        sa.Column("source", sa.String(length=500), nullable=True),
        sa.Column("rights_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "mood IN ('calm', 'energetic', 'festive', 'emotion')",
            name=op.f("ck_music_tracks_mood"),
        ),
        sa.CheckConstraint(
            "(workspace_id IS NULL AND license IS NOT NULL AND source IS NOT NULL)"
            " OR (workspace_id IS NOT NULL AND rights_confirmed_at IS NOT NULL)",
            name=op.f("ck_music_tracks_rights"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_music_tracks_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["media_id"],
            ["media.id"],
            name=op.f("fk_music_tracks_media_id_media"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_music_tracks")),
        sa.UniqueConstraint("media_id", name=op.f("uq_music_tracks_media_id")),
    )
    op.create_index(op.f("ix_music_tracks_workspace_id"), "music_tracks", ["workspace_id"])
    # Lue et écrite par l'API seulement, jamais par le navigateur.
    op.execute("ALTER TABLE music_tracks ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("music_tracks")
