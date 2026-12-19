"""Comptes & espaces : utilisateurs, espaces (clients) et appartenances."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check


class WorkspaceKind(StrEnum):
    PERSONAL = "personal"
    BRAND = "brand"
    AGENCY = "agency"


class MembershipRole(StrEnum):
    OWNER = "owner"  # créateur de l'espace : un seul, jamais transmis ni attribué
    ADMIN = "admin"
    CREATIVE = "creative"
    MEDIA_BUYER = "media_buyer"
    CLIENT_VIEWER = "client_viewer"


# Rôles que l'on peut donner : par invitation ou en changeant le rôle d'un membre.
ASSIGNABLE_ROLES = tuple(role for role in MembershipRole if role is not MembershipRole.OWNER)


class User(UUIDPrimaryKey, Timestamps, Base):
    """Utilisateur. Son id est celui de l'utilisateur Supabase (auth.users.id)."""

    __tablename__ = "users"
    __table_args__ = (
        # Une seule forme par adresse : l'unicité ne dépend pas de la casse.
        CheckConstraint("email = lower(email)", name="email_lowercase"),
    )

    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str | None] = mapped_column(String(120))
    avatar_url: Mapped[str | None] = mapped_column(Text)
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, server_default=false())


class Workspace(UUIDPrimaryKey, Timestamps, Base):
    """Espace de travail : un client (marque), une agence ou un espace personnel."""

    __tablename__ = "workspaces"
    __table_args__ = (enum_check("kind", WorkspaceKind),)

    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[WorkspaceKind] = mapped_column(String(20))


class Membership(Timestamps, Base):
    """Appartenance d'un utilisateur à un espace, avec son rôle (« owner » : son créateur)."""

    __tablename__ = "memberships"
    __table_args__ = (
        enum_check("role", MembershipRole),
        # Un seul propriétaire par espace.
        Index(
            "uq_memberships_owner",
            "workspace_id",
            unique=True,
            postgresql_where=text("role = 'owner'"),
        ),
    )

    # La clé primaire (workspace_id, user_id) sert aussi d'index pour workspace_id.
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[MembershipRole] = mapped_column(String(20))


class Invitation(UUIDPrimaryKey, Timestamps, Base):
    """Invitation à rejoindre un espace, envoyée par e-mail. Son état se déduit des dates."""

    __tablename__ = "invitations"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        enum_check("role", ASSIGNABLE_ROLES),  # on ne devient jamais propriétaire par invitation
        # Seul un membre de l'espace peut inviter. S'il en part, ses invitations restent valables.
        ForeignKeyConstraint(
            ["workspace_id", "invited_by"],
            ["memberships.workspace_id", "memberships.user_id"],
            ondelete="SET NULL (invited_by)",
        ),
        CheckConstraint(
            "accepted_at IS NULL OR revoked_at IS NULL", name="not_accepted_and_revoked"
        ),
        # Une seule invitation en attente par adresse et par espace. Une invitation expirée
        # compte encore comme « en attente » : le service la révoque avant d'en créer une autre.
        Index(
            "uq_invitations_pending",
            "workspace_id",
            "email",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[MembershipRole] = mapped_column(String(20))
    # SHA-256 du jeton ; le jeton lui-même n'existe que dans l'e-mail.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
