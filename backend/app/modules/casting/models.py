"""Casting (quel talent joue quel rôle, avec quelle voix) et images de référence d'un projet."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPrimaryKey, enum_check
from app.modules.casting.rules import LABEL_MAX, ROLE_KEY_MAX, RefKind


class ProjectTalent(Base):
    """Classe d'association Project — Talent : le talent qui joue un rôle du Studio.

    Clé (project_id, role_key) : un seul talent par rôle. Un talent ne joue qu'un rôle par
    projet. role_key est une clé des rôles du profil du Studio (host, h1…), vérifiée par le code.
    La table talents n'est pas modifiée : un talent public sert dans autant de projets que voulu.
    """

    __tablename__ = "project_talents"
    __table_args__ = (UniqueConstraint("project_id", "talent_id"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    role_key: Mapped[str] = mapped_column(String(ROLE_KEY_MAX), primary_key=True)
    # RESTRICT : un talent n'est jamais effacé (suppression douce, deleted_at).
    talent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("talents.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProjectVoice(Base):
    """Classe d'association Project — Voice : la voix d'un rôle, choisie à part du talent.

    Clé (project_id, role_key) : une seule voix par rôle. La même voix peut servir à plusieurs
    rôles. role_key est une clé des rôles du Studio (host, h1…), un des interlocuteurs d'une
    conversation (contact, moi) ou « voiceover » pour la voix off ; vérifiée par le code.
    """

    __tablename__ = "project_voices"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    role_key: Mapped[str] = mapped_column(String(ROLE_KEY_MAX), primary_key=True)
    # RESTRICT : une voix n'est jamais effacée (is_active).
    voice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("voices.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MediaReference(UUIDPrimaryKey, Base):
    """Une fiche de référence du projet : personnage, produit, taille ou décor.

    Appartient à un seul projet, contient un seul média, ajoutée par un seul utilisateur.
    approved_at : rempli quand la fiche est approuvée ; une nouvelle image l'efface. J18 joint ces
    fiches à chaque plan généré.

    La fiche d'un talent et celle d'un produit leur appartiennent (media.talent_id,
    media.product_id) : le projet n'en garde une ligne qu'à l'approbation, ou pour une tenue
    propre au projet.
    """

    __tablename__ = "media_references"
    __table_args__ = (
        enum_check("kind", RefKind),
        CheckConstraint("position >= 0", name="position_positive"),
        UniqueConstraint(
            "project_id", "kind", "position", name="uq_media_references_project_kind_position"
        ),
        # Une image n'apparaît qu'une fois dans un projet ; la fiche d'un produit sert dans toutes
        # ses vidéos.
        UniqueConstraint("project_id", "media_id", name="uq_media_references_project_media"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    media_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media.id", ondelete="CASCADE"))
    kind: Mapped[RefKind] = mapped_column(String(15))
    label: Mapped[str] = mapped_column(String(LABEL_MAX))
    # Rang du rôle ou du décor dans le profil du Studio ; 0 pour le produit et la taille.
    position: Mapped[int] = mapped_column(SmallInteger)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
