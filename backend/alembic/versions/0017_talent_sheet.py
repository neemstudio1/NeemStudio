"""Création d'un personnage en deux temps : portrait, puis fiche complète.

- media.talent_slot : + sheet (la fiche : face, profil, dos et gros plans sur une image) ;
- talents.consent_confirmed_at : date où le client a confirmé l'accord de la personne en photo.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-28 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SLOTS = (
    "'portrait', 'face', 'three_quarter', 'profile', 'full_body', 'expression_1', 'expression_2',"
    " 'expression_3', 'expression_4', 'expression_5', 'expression_6'"
)


def _slots(allowed: str) -> None:
    op.drop_constraint(op.f("ck_media_talent_slot"), "media", type_="check")
    op.create_check_constraint(op.f("ck_media_talent_slot"), "media", f"talent_slot IN ({allowed})")


def upgrade() -> None:
    _slots(f"{SLOTS}, 'sheet'")
    op.add_column(
        "talents", sa.Column("consent_confirmed_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("talents", "consent_confirmed_at")
    op.execute("DELETE FROM media WHERE talent_slot = 'sheet'")
    _slots(SLOTS)
