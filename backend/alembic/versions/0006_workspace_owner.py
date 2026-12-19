"""Rôle propriétaire : un seul par espace ; une invitation est liée au membre qui l'envoie.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-19 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ASSIGNABLE = "role IN ('admin', 'creative', 'media_buyer', 'client_viewer')"
ALL_ROLES = "role IN ('owner', 'admin', 'creative', 'media_buyer', 'client_viewer')"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_memberships_role"), "memberships", type_="check")
    op.create_check_constraint(op.f("ck_memberships_role"), "memberships", ALL_ROLES)
    # Propriétaire : le créateur s'il est encore membre, sinon l'administrateur le plus ancien.
    op.execute(
        """
        UPDATE memberships AS m SET role = 'owner'
        FROM (
            SELECT DISTINCT ON (c.workspace_id) c.workspace_id, c.user_id
            FROM memberships c JOIN workspaces w ON w.id = c.workspace_id
            WHERE c.user_id = w.created_by OR c.role = 'admin'
            ORDER BY c.workspace_id, (c.user_id = w.created_by) IS TRUE DESC,
                     c.created_at, c.user_id
        ) AS chosen
        WHERE m.workspace_id = chosen.workspace_id AND m.user_id = chosen.user_id
        """
    )
    op.create_index(
        "uq_memberships_owner",
        "memberships",
        ["workspace_id"],
        unique=True,
        postgresql_where=sa.text("role = 'owner'"),
    )
    op.drop_index(op.f("ix_workspaces_created_by"), table_name="workspaces")
    op.drop_column("workspaces", "created_by")

    op.drop_constraint(op.f("fk_invitations_invited_by_users"), "invitations", type_="foreignkey")
    # L'auteur n'est plus membre : l'invitation reste, sans auteur.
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


def downgrade() -> None:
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
    op.add_column("workspaces", sa.Column("created_by", sa.Uuid(), nullable=True))
    op.execute(
        """
        UPDATE workspaces AS w SET created_by = m.user_id
        FROM memberships m WHERE m.workspace_id = w.id AND m.role = 'owner'
        """
    )
    op.create_foreign_key(
        op.f("fk_workspaces_created_by_users"),
        "workspaces",
        "users",
        ["created_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_workspaces_created_by"), "workspaces", ["created_by"], unique=False)
    op.drop_index(
        "uq_memberships_owner",
        table_name="memberships",
        postgresql_where=sa.text("role = 'owner'"),
    )
    op.drop_constraint(op.f("ck_memberships_role"), "memberships", type_="check")
    op.execute("UPDATE memberships SET role = 'admin' WHERE role = 'owner'")
    op.create_check_constraint(op.f("ck_memberships_role"), "memberships", ASSIGNABLE)
