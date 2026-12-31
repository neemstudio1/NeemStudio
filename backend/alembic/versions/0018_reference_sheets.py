"""Fiches de référence : produit, taille et décor.

- media.product_id + media.product_slot remplacent la table product_media : un média appartient à
  un seul produit, à une seule place (photo_1 à photo_4, sheet pour la fiche des neuf vues). Les
  photos existantes sont déplacées ;
- products.height_cm, width_cm : vraies mesures, pour la fiche de taille ;
- media_references.kind : + character (tenue propre au projet), + scale, - talent_product.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-29 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _kinds(allowed: str) -> None:
    op.drop_constraint(op.f("ck_media_references_kind"), "media_references", type_="check")
    op.create_check_constraint(
        op.f("ck_media_references_kind"), "media_references", f"kind IN ({allowed})"
    )


def upgrade() -> None:
    op.add_column("media", sa.Column("product_id", sa.Uuid(), nullable=True))
    op.add_column("media", sa.Column("product_slot", sa.String(length=15), nullable=True))
    op.create_foreign_key(
        op.f("fk_media_product_id_products"),
        "media",
        "products",
        ["product_id"],
        ["id"],
        ondelete="CASCADE",
    )
    # Un média supprimé (suppression douce) libère sa place.
    op.execute(
        "UPDATE media m SET product_id = pm.product_id,"
        " product_slot = 'photo_' || (pm.position + 1)"
        " FROM product_media pm WHERE pm.media_id = m.id AND m.deleted_at IS NULL"
    )
    op.create_unique_constraint(
        op.f("uq_media_product_id"), "media", ["product_id", "product_slot"]
    )
    op.create_check_constraint(
        op.f("ck_media_product_slot"),
        "media",
        "product_slot IN ('photo_1', 'photo_2', 'photo_3', 'photo_4', 'sheet')",
    )
    op.create_check_constraint(
        op.f("ck_media_product_slot_pair"),
        "media",
        "(product_id IS NULL) = (product_slot IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_media_product_alone"),
        "media",
        "product_id IS NULL OR (talent_id IS NULL AND voice_id IS NULL)",
    )
    op.drop_table("product_media")

    op.add_column("products", sa.Column("height_cm", sa.Numeric(5, 1), nullable=True))
    op.add_column("products", sa.Column("width_cm", sa.Numeric(5, 1), nullable=True))
    op.create_check_constraint(
        op.f("ck_products_size_positive"), "products", "height_cm > 0 AND width_cm > 0"
    )

    # Anciennes images de l'étape (photos, packshots, talent avec le produit, décor en une vue) :
    # ce ne sont pas des fiches. Les fichiers restent dans la médiathèque.
    op.execute("DELETE FROM media_references")
    _kinds("'character', 'product', 'scale', 'set'")


def downgrade() -> None:
    op.execute("DELETE FROM media_references")
    _kinds("'product', 'talent_product', 'set'")
    op.drop_constraint(op.f("ck_products_size_positive"), "products", type_="check")
    op.drop_column("products", "width_cm")
    op.drop_column("products", "height_cm")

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
    op.execute("ALTER TABLE product_media ENABLE ROW LEVEL SECURITY")
    op.execute(
        "INSERT INTO product_media (product_id, position, media_id)"
        " SELECT product_id, right(product_slot, 1)::smallint - 1, id FROM media"
        " WHERE product_slot LIKE 'photo_%'"
    )
    op.drop_constraint(op.f("ck_media_product_alone"), "media", type_="check")
    op.drop_constraint(op.f("ck_media_product_slot_pair"), "media", type_="check")
    op.drop_constraint(op.f("ck_media_product_slot"), "media", type_="check")
    op.drop_constraint(op.f("uq_media_product_id"), "media", type_="unique")
    op.drop_constraint(op.f("fk_media_product_id_products"), "media", type_="foreignkey")
    op.drop_column("media", "product_slot")
    op.drop_column("media", "product_id")
