"""Médias : fichiers des espaces (images, vidéos, sons).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12 08:21:54.685102
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "media",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=True),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("thumbnail_key", sa.String(length=512), nullable=True),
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
            # Figée ici : la liste vit dans app/modules/media/rules.py (FILE_TYPES).
            "(kind = 'image' AND mime_type IN ('image/jpeg', 'image/png', 'image/webp'))"
            " OR (kind = 'video' AND mime_type IN ('video/mp4', 'video/quicktime'))"
            " OR (kind = 'audio' AND mime_type IN ('audio/mpeg', 'audio/wav', 'audio/mp4'))",
            name=op.f("ck_media_mime_type"),
        ),
        sa.CheckConstraint("kind IN ('image', 'video', 'audio')", name=op.f("ck_media_kind")),
        sa.CheckConstraint(
            "source IN ('upload', 'generated', 'import')", name=op.f("ck_media_source")
        ),
        sa.CheckConstraint(
            "status IN ('uploading', 'ready', 'failed')", name=op.f("ck_media_status")
        ),
        sa.CheckConstraint(
            "(width IS NULL OR width > 0) AND (height IS NULL OR height > 0)"
            " AND (duration_ms IS NULL OR duration_ms > 0)",
            name=op.f("ck_media_dimensions_positive"),
        ),
        sa.CheckConstraint("size_bytes > 0", name=op.f("ck_media_size_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_media_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_media_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_media")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_media_storage_key")),
    )
    op.create_index(op.f("ix_media_created_by"), "media", ["created_by"], unique=False)
    op.create_index(
        "ix_media_workspace_id_created_at", "media", ["workspace_id", "created_at"], unique=False
    )
    op.execute("ALTER TABLE media ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_media_workspace_id_created_at", table_name="media")
    op.drop_index(op.f("ix_media_created_by"), table_name="media")
    op.drop_table("media")
