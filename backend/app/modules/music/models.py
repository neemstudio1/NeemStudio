"""Musiques : celles de la bibliothèque NEEM, et celles importées par un espace."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPrimaryKey, enum_check
from app.modules.music.rules import LICENSE_MAX, SOURCE_MAX, TITLE_MAX, Mood


class MusicTrack(UUIDPrimaryKey, Base):
    """Une musique. Sa durée et qui l'a importée sont dans son média."""

    __tablename__ = "music_tracks"
    __table_args__ = (
        enum_check("mood", Mood),
        # NEEM : on sait d'où elle vient et ce qu'on a le droit d'en faire. Importée : le client a
        # déclaré en avoir les droits.
        CheckConstraint(
            "(workspace_id IS NULL AND license IS NOT NULL AND source IS NOT NULL)"
            " OR (workspace_id IS NOT NULL AND rights_confirmed_at IS NOT NULL)",
            name="rights",
        ),
        UniqueConstraint("media_id"),
    )

    # NULL : bibliothèque NEEM, proposée à tous les espaces.
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    media_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(TITLE_MAX))
    # NULL : musique importée.
    mood: Mapped[Mood | None] = mapped_column(String(20))
    license: Mapped[str | None] = mapped_column(String(LICENSE_MAX))
    source: Mapped[str | None] = mapped_column(String(SOURCE_MAX))
    rights_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Faux : retirée de la bibliothèque et des montages ; les vidéos déjà exportées restent.
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
