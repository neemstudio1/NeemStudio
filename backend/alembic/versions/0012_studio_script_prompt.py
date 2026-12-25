"""studios.script_prompt : le prompt de chaque Studio pour l'IA qui écrit les scripts.

Rempli par le seed du catalogue (catalog/data/studios.yaml).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-25 07:42:52.440055
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("studios", sa.Column("script_prompt", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("studios", "script_prompt")
