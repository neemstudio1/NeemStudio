"""Essais de génération : chaque vidéo faite pour un plan, jamais écrasée."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPrimaryKey


class ShotGeneration(UUIDPrimaryKey, Base):
    """Un essai. Le modèle, l'état, le coût et ce qui a été envoyé sont dans son job ; la vignette,
    dans le média de la vidéo."""

    __tablename__ = "shot_generations"
    __table_args__ = (
        CheckConstraint("attempt > 0", name="attempt_positive"),
        UniqueConstraint("shot_id", "attempt"),
        UniqueConstraint("job_id"),
        # La vidéo retenue pour le montage : une seule par plan.
        Index(
            "uq_shot_generations_shot_id_selected",
            "shot_id",
            unique=True,
            postgresql_where=text("is_selected"),
        ),
    )

    shot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shots.id", ondelete="CASCADE"))
    attempt: Mapped[int] = mapped_column(SmallInteger)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    # Voix du plan, enregistrée avant la vidéo ; un autre essai la réutilise si rien n'a changé.
    # NULL : aucune parole, ou pas encore enregistrée.
    voice_media_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("media.id", ondelete="SET NULL"), index=True
    )
    # NULL tant que la vidéo n'est pas prête.
    video_media_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("media.id", ondelete="SET NULL"), index=True
    )
    is_selected: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
