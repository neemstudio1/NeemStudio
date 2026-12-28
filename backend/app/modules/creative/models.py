"""Scripts d'un projet : une ligne par version proposée, et ses répliques dans l'ordre."""

import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check
from app.modules.catalog.rules import ScriptKind
from app.modules.creative.rules import (
    BEAT_KEY_MAX,
    DIRECTION_MAX,
    NAME_MAX,
    ROLE_MAX,
    SUMMARY_MAX,
    ScriptSource,
)


class Script(UUIDPrimaryKey, Timestamps, Base):
    """Une version du script (V1, V2…). Une seule est choisie par projet."""

    __tablename__ = "scripts"
    __table_args__ = (
        enum_check("kind", ScriptKind),
        enum_check("source", ScriptSource),
        CheckConstraint("version_no >= 1", name="version_no_positive"),
        UniqueConstraint("project_id", "version_no"),
        # Une seule version choisie par projet.
        Index(
            "uq_scripts_project_id_selected",
            "project_id",
            unique=True,
            postgresql_where=text("is_selected"),
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    version_no: Mapped[int] = mapped_column(SmallInteger)
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    summary: Mapped[str | None] = mapped_column(String(SUMMARY_MAX))
    kind: Mapped[ScriptKind] = mapped_column(String(10))
    source: Mapped[ScriptSource] = mapped_column(String(10))
    is_selected: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Version du gabarit de prompt qui l'a écrite ; NULL pour une version écrite à la main.
    prompt_version: Mapped[str | None] = mapped_column(String(20))
    # Génération qui l'a produite.
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    # Auteur d'une version écrite à la main ; NULL si générée.
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )


class ScriptBeat(UUIDPrimaryKey, Base):
    """Une réplique : qui parle, ce qu'on entend, ce qu'on voit. Son début se calcule."""

    __tablename__ = "script_beats"
    __table_args__ = (
        CheckConstraint("position >= 0", name="position_positive"),
        UniqueConstraint("script_id", "position"),
    )

    script_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scripts.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(SmallInteger)
    # Partie du script : Hook, Body ou CTA. Les scripts d'avant ont d'autres noms (Problème,
    # Preuve…), rangés à la lecture par rules.part_of.
    beat_key: Mapped[str] = mapped_column(String(BEAT_KEY_MAX))
    # Clé d'un rôle du Studio (h1, h2…) ; NULL : voix off. Vérifiée par le service.
    speaker_role: Mapped[str | None] = mapped_column(String(ROLE_MAX))
    text: Mapped[str] = mapped_column(Text)
    direction: Mapped[str | None] = mapped_column(String(DIRECTION_MAX))
