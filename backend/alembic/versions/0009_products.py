"""Produits : la fiche (et la dernière lecture de son lien), ses photos ; projects.product_id.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-22 07:49:51.198964
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("brand_name", sa.String(length=120), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=60), nullable=True),
        sa.Column("audience", sa.String(length=300), nullable=True),
        sa.Column("price_amount", sa.BigInteger(), nullable=True),
        sa.Column("price_currency", sa.String(length=3), nullable=True),
        sa.Column(
            "price_status", sa.String(length=12), server_default="to_confirm", nullable=False
        ),
        sa.Column(
            "analysis",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column(
            "extraction_method", sa.String(length=10), server_default="manual", nullable=False
        ),
        sa.Column("page_text", sa.Text(), nullable=True),
        sa.Column(
            "raw_payload", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "found_images",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("failure_reason", sa.String(length=20), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("analysis_job_id", sa.Uuid(), nullable=True),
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
            "extraction_method IN ('shopify', 'firecrawl', 'manual')",
            name=op.f("ck_products_extraction_method"),
        ),
        sa.CheckConstraint(
            "failure_reason IN ('invalid_url', 'timeout', 'blocked', 'empty',"
            " 'quota_exceeded', 'ai_failed')",
            name=op.f("ck_products_failure_reason"),
        ),
        sa.CheckConstraint(
            "price_currency ~ '^[A-Z]{3}$'", name=op.f("ck_products_price_currency_iso")
        ),
        sa.CheckConstraint(
            "price_status IN ('to_confirm', 'confirmed')", name=op.f("ck_products_price_status")
        ),
        sa.CheckConstraint(
            "(price_amount IS NULL) = (price_currency IS NULL)", name=op.f("ck_products_price_pair")
        ),
        sa.CheckConstraint(
            "char_length(page_text) <= 40000", name=op.f("ck_products_page_text_max")
        ),
        sa.CheckConstraint("price_amount >= 0", name=op.f("ck_products_price_positive")),
        sa.ForeignKeyConstraint(
            ["analysis_job_id"],
            ["jobs.id"],
            name=op.f("fk_products_analysis_job_id_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_products_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_products_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_products")),
    )
    op.create_index(
        op.f("ix_products_analysis_job_id"), "products", ["analysis_job_id"], unique=False
    )
    op.create_index(op.f("ix_products_created_by"), "products", ["created_by"], unique=False)
    op.create_index(
        "ix_products_workspace_id_source_url",
        "products",
        ["workspace_id", "source_url", "fetched_at"],
        unique=False,
    )
    op.create_index(
        "ix_products_workspace_id_updated_at",
        "products",
        ["workspace_id", "updated_at"],
        unique=False,
    )
    op.create_table(
        "product_media",
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("media_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "position BETWEEN 0 AND 3", name=op.f("ck_product_media_position_range")
        ),
        sa.ForeignKeyConstraint(
            ["media_id"],
            ["media.id"],
            name=op.f("fk_product_media_media_id_media"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_product_media_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("product_id", "position", name=op.f("pk_product_media")),
        sa.UniqueConstraint("media_id", name=op.f("uq_product_media_media_id")),
    )
    op.add_column("projects", sa.Column("product_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_projects_product_id"), "projects", ["product_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_projects_product_id_products"),
        "projects",
        "products",
        ["product_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.execute("ALTER TABLE products ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE product_media ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_constraint(op.f("fk_projects_product_id_products"), "projects", type_="foreignkey")
    op.drop_index(op.f("ix_projects_product_id"), table_name="projects")
    op.drop_column("projects", "product_id")
    op.drop_table("product_media")
    op.drop_index("ix_products_workspace_id_updated_at", table_name="products")
    op.drop_index("ix_products_workspace_id_source_url", table_name="products")
    op.drop_index(op.f("ix_products_created_by"), table_name="products")
    op.drop_index(op.f("ix_products_analysis_job_id"), table_name="products")
    op.drop_table("products")
