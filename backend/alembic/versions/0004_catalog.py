"""Catalogue : Studios, modèles d'IA, formats publicitaires (tables globales, sans espace).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-17 22:35:47.199254
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_models",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("slug", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("provider", sa.String(length=60), nullable=False),
        sa.Column("provider_ref", sa.String(length=200), nullable=True),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("pricing_unit", sa.String(length=20), nullable=False),
        sa.Column("credit_cost", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("durations_s", postgresql.ARRAY(sa.Integer()), nullable=True),
        sa.Column("badge", sa.String(length=20), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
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
            "kind IN ('llm', 'image', 'video', 'tts', 'lipsync')", name=op.f("ck_ai_models_kind")
        ),
        sa.CheckConstraint(
            "pricing_unit IN ('per_image', 'per_5s_video', 'per_1000_chars', 'per_1000_tokens')",
            name=op.f("ck_ai_models_pricing_unit"),
        ),
        sa.CheckConstraint("credit_cost >= 0", name=op.f("ck_ai_models_credit_cost_positive")),
        sa.CheckConstraint(
            "durations_s IS NULL OR (cardinality(durations_s) > 0 AND 0 < ALL(durations_s))",
            name=op.f("ck_ai_models_durations_positive"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_models")),
        sa.UniqueConstraint("slug", name=op.f("uq_ai_models_slug")),
    )
    op.create_table(
        "studios",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("slug", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("format_code", sa.String(length=10), nullable=True),
        sa.Column("image_key", sa.String(length=512), nullable=True),
        sa.Column("categories", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("steps", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("profile", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("is_hot", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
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
            "categories <@ ARRAY['paid', 'organic', 'ugc', 'product', 'story', 'anim']::text[]",
            name=op.f("ck_studios_categories"),
        ),
        sa.CheckConstraint(
            "steps <@ ARRAY['product', 'strategy', 'script', 'cast', 'refs', 'board', 'gen', "
            "'edit']::text[]",
            name=op.f("ck_studios_steps"),
        ),
        sa.CheckConstraint("cardinality(steps) > 0", name=op.f("ck_studios_steps_not_empty")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_studios")),
        sa.UniqueConstraint("slug", name=op.f("uq_studios_slug")),
    )
    op.create_table(
        "ad_formats",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("channel", sa.String(length=10), nullable=False),
        sa.Column("slug", sa.String(length=60), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("media_kind", sa.String(length=10), nullable=False),
        sa.Column("image_key", sa.String(length=512), nullable=True),
        sa.Column("studio_id", sa.Uuid(), nullable=True),
        sa.Column(
            "placements",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("duration_hint", sa.String(length=20), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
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
        sa.CheckConstraint("channel IN ('meta', 'social')", name=op.f("ck_ad_formats_channel")),
        sa.CheckConstraint(
            "media_kind IN ('image', 'video', 'carousel')", name=op.f("ck_ad_formats_media_kind")
        ),
        sa.ForeignKeyConstraint(
            ["studio_id"],
            ["studios.id"],
            name=op.f("fk_ad_formats_studio_id_studios"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ad_formats")),
        sa.UniqueConstraint("channel", "slug", name="uq_ad_formats_channel_slug"),
    )
    op.create_index(op.f("ix_ad_formats_studio_id"), "ad_formats", ["studio_id"], unique=False)
    # Lu uniquement par l'API (rôle serveur) : aucun accès direct depuis le navigateur.
    for table in ("studios", "ai_models", "ad_formats"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index(op.f("ix_ad_formats_studio_id"), table_name="ad_formats")
    op.drop_table("ad_formats")
    op.drop_table("studios")
    op.drop_table("ai_models")
