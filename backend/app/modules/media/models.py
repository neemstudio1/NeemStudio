"""Médias : un fichier stocké (image, vidéo, son) appartenant à un espace, ou à NEEM (system)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check
from app.modules.media.rules import MediaKind, MediaSource, MediaStatus, mime_check_sql
from app.modules.products.rules import ProductSlot
from app.modules.talents.rules import TalentSlot


class Media(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "media"
    __table_args__ = (
        enum_check("kind", MediaKind),
        enum_check("status", MediaStatus),
        enum_check("source", MediaSource),
        CheckConstraint(mime_check_sql(), name="mime_type"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint(
            "(width IS NULL OR width > 0) AND (height IS NULL OR height > 0)"
            " AND (duration_ms IS NULL OR duration_ms > 0)",
            name="dimensions_positive",
        ),
        # Listes d'un espace, des plus récents aux plus anciens ; sert aussi d'index à workspace_id.
        Index("ix_media_workspace_id_created_at", "workspace_id", "created_at"),
        # Sans espace : seulement les fichiers fournis par NEEM (talents publics, extraits de voix).
        CheckConstraint(
            "workspace_id IS NOT NULL OR source = 'system'", name="workspace_or_system"
        ),
        # Talent et place vont ensemble ; une seule image par place (sert d'index à talent_id).
        enum_check("talent_slot", TalentSlot),
        CheckConstraint("(talent_id IS NULL) = (talent_slot IS NULL)", name="talent_slot_pair"),
        UniqueConstraint("talent_id", "talent_slot"),
        # Extrait d'une voix : un seul par voix (sert d'index à voice_id), jamais d'un talent.
        UniqueConstraint("voice_id"),
        CheckConstraint("voice_id IS NULL OR talent_id IS NULL", name="talent_or_voice"),
        # Produit et place vont ensemble ; un seul média par place (sert d'index à product_id).
        enum_check("product_slot", ProductSlot),
        CheckConstraint("(product_id IS NULL) = (product_slot IS NULL)", name="product_slot_pair"),
        UniqueConstraint("product_id", "product_slot"),
        CheckConstraint(
            "product_id IS NULL OR (talent_id IS NULL AND voice_id IS NULL)", name="product_alone"
        ),
    )

    # NULL : fichier fourni par NEEM (source = system), visible par tous les espaces.
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    kind: Mapped[MediaKind] = mapped_column(String(10))
    status: Mapped[MediaStatus] = mapped_column(String(10))
    source: Mapped[MediaSource] = mapped_column(String(10))
    # ws/{workspace_id}/{kind}/{aaaa}/{mm}/{uuid}.{ext}
    storage_key: Mapped[str] = mapped_column(String(512), unique=True)
    original_name: Mapped[str | None] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    # Vide tant que la miniature n'est pas prête (et toujours pour l'audio).
    thumbnail_key: Mapped[str | None] = mapped_column(String(512))
    # Conserve le média si son auteur supprime son compte.
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    # Talent dont c'est un média (portrait, fiche), et sa place. Talent supprimé :
    # ses médias aussi.
    talent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("talents.id", ondelete="CASCADE")
    )
    talent_slot: Mapped[TalentSlot | None] = mapped_column(String(15))
    # Voix dont c'est l'extrait à écouter.
    voice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("voices.id", ondelete="CASCADE"))
    # Produit dont c'est une photo ou la fiche, et sa place. Remplacé : il quitte sa place mais
    # reste dans la médiathèque.
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE")
    )
    product_slot: Mapped[ProductSlot | None] = mapped_column(String(15))
    # Suppression logique : le fichier est purgé plus tard.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
