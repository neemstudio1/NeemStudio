"""Comptes & espaces : utilisateurs, espaces (clients) et appartenances."""

import uuid
from enum import StrEnum

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check


class WorkspaceKind(StrEnum):
    PERSONAL = "personal"
    BRAND = "brand"
    AGENCY = "agency"


class MembershipRole(StrEnum):
    ADMIN = "admin"
    CREATIVE = "creative"
    MEDIA_BUYER = "media_buyer"
    CLIENT_VIEWER = "client_viewer"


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
    # Conserve l'espace si son créateur supprime son compte.
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )


class Membership(Timestamps, Base):
    """Appartenance d'un utilisateur à un espace, avec son rôle."""

    __tablename__ = "memberships"
    __table_args__ = (enum_check("role", MembershipRole),)

    # La clé primaire (workspace_id, user_id) sert aussi d'index pour workspace_id.
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[MembershipRole] = mapped_column(String(20))
