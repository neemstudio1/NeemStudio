"""Invitation reliée à son auteur (users) et à son espace, plus au membre qui l'a envoyée.

Un membre retiré de l'espace ne fait plus perdre l'auteur de ses invitations : elles restent
valables et gardent leur auteur. Le service vérifie qu'il est membre au moment d'inviter.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-23 08:09:24.185854
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        op.f("fk_invitations_workspace_id_memberships"), "invitations", type_="foreignkey"
    )
    op.create_foreign_key(
        op.f("fk_invitations_invited_by_users"),
        "invitations",
        "users",
        ["invited_by"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_invitations_invited_by_users"), "invitations", type_="foreignkey")
    # L'ancienne règle exige que l'auteur soit membre : sinon, l'invitation reste sans auteur.
    op.execute(
        """
        UPDATE invitations AS i SET invited_by = NULL
        WHERE invited_by IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM memberships m
            WHERE m.workspace_id = i.workspace_id AND m.user_id = i.invited_by
        )
        """
    )
    op.create_foreign_key(
        op.f("fk_invitations_workspace_id_memberships"),
        "invitations",
        "memberships",
        ["workspace_id", "invited_by"],
        ["workspace_id", "user_id"],
        ondelete="SET NULL (invited_by)",
    )
