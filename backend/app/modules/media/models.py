"""Médias : un fichier stocké (image, vidéo, son) appartenant à un espace."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check
from app.modules.media.rules import MediaKind, MediaSource, MediaStatus, mime_check_sql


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
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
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
    # Suppression logique : le fichier est purgé plus tard.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
