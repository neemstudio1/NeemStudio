"""Rendus : les vidéos finales d'un projet, toutes gardées."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPrimaryKey


class Render(UUIDPrimaryKey, Base):
    """Une vidéo finale et sa recette (recipe.Recipe), figée. Son état est dans son job."""

    __tablename__ = "renders"
    __table_args__ = (UniqueConstraint("job_id"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    # NULL tant que le MP4 n'est pas prêt.
    media_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("media.id", ondelete="SET NULL"), index=True
    )
    recipe: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Retrouve la vidéo déjà faite avec la même recette.
    recipe_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
