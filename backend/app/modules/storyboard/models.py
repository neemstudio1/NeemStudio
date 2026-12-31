"""Plans d'un projet : une vidéo par réplique du script."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check
from app.modules.storyboard.rules import CAMERA_MAX, TITLE_MAX, CameraAngle


class Shot(UUIDPrimaryKey, Timestamps, Base):
    """Un plan : un morceau d'une réplique du script, sa caméra et son modèle vidéo.

    Les textes des plans d'une réplique, mis bout à bout, sont le texte de cette réplique. Qui
    parle est lu sur la réplique ; la qualité, sur le projet ; le décor est celui de la vidéo ; le
    prix se calcule.
    """

    __tablename__ = "shots"
    __table_args__ = (
        enum_check("angle", CameraAngle),
        CheckConstraint("position >= 0", name="position_positive"),
        CheckConstraint("duration_s > 0", name="duration_positive"),
        UniqueConstraint("project_id", "position"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    beat_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("script_beats.id", ondelete="CASCADE"), index=True
    )
    # RESTRICT : un modèle se désactive, il ne se supprime pas.
    model_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_models.id", ondelete="RESTRICT"), index=True
    )
    position: Mapped[int] = mapped_column(SmallInteger)
    title: Mapped[str] = mapped_column(String(TITLE_MAX))
    # Ce qui est dit pendant le plan ; vide : aucune parole.
    text: Mapped[str] = mapped_column(Text)
    duration_s: Mapped[int] = mapped_column(SmallInteger)
    camera: Mapped[str] = mapped_column(String(CAMERA_MAX))
    angle: Mapped[CameraAngle] = mapped_column(
        String(12), server_default=CameraAngle.EYE_LEVEL.value
    )
    # Clés des rôles à l'écran (host, h1…), vérifiées par le service ; vide : personne.
    characters: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=sql_text("'{}'"))
    shows_product: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    # Ce qu'on voit. NULL : écrit par l'application d'après les autres colonnes.
    prompt: Mapped[str | None] = mapped_column(Text)
    # Rempli à l'approbation ; toute modification du plan l'efface.
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
