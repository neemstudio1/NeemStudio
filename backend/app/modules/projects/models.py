"""Projets : une vidéo en cours de création, ses étapes et ses instantanés."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check
from app.modules.catalog.rules import ProjectStep, VideoQuality
from app.modules.projects.rules import ProjectRatio, ProjectStatus, StepStatus, VersionReason


class Project(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "projects"
    __table_args__ = (
        enum_check("status", ProjectStatus),
        enum_check("current_step", ProjectStep),
        enum_check("ratio", ProjectRatio),
        enum_check("video_quality", VideoQuality),
        CheckConstraint("target_duration_s > 0", name="target_duration_positive"),
        CheckConstraint("version >= 0", name="version_positive"),
        # Liste d'un espace, du plus récent au plus ancien ; sert aussi d'index à workspace_id.
        Index("ix_projects_workspace_id_updated_at", "workspace_id", "updated_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    # RESTRICT : un Studio se désactive, il ne se supprime pas.
    studio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("studios.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[ProjectStatus] = mapped_column(
        String(20), server_default=ProjectStatus.DRAFT.value
    )
    # Étape où reprendre : la dernière sur laquelle on a travaillé.
    current_step: Mapped[ProjectStep] = mapped_column(String(10))
    ratio: Mapped[ProjectRatio] = mapped_column(
        String(5), server_default=ProjectRatio.VERTICAL.value
    )
    target_duration_s: Mapped[int | None] = mapped_column(Integer)
    # Résolution des plans vidéo : elle fixe leur prix.
    video_quality: Mapped[VideoQuality] = mapped_column(
        String(5), server_default=VideoQuality.Q720.value
    )
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # Numéro du dernier instantané (0 : aucun).
    version: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    cover_media_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("media.id", ondelete="SET NULL"), index=True
    )
    # Produit présenté (étape Produit). Produit supprimé : le projet reste, sans produit.
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), index=True
    )
    # Conserve le projet si son auteur supprime son compte.
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectStepRow(Base):
    """Une étape d'un projet. La liste est figée à la création du projet.

    Pas de workspace_id : toujours lue via son projet, lui-même filtré par l'espace.
    """

    __tablename__ = "project_steps"
    __table_args__ = (
        enum_check("step", ProjectStep),
        enum_check("status", StepStatus),
        CheckConstraint("position >= 0", name="position_positive"),
        CheckConstraint("(status = 'done') = (validated_at IS NOT NULL)", name="done_validated_at"),
        UniqueConstraint("project_id", "position"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    step: Mapped[ProjectStep] = mapped_column(String(10), primary_key=True)
    position: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[StepStatus] = mapped_column(String(10), server_default=StepStatus.TODO.value)
    # Saisie de l'étape ; sa forme est définie par chaque étape (J12 à J23).
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    validated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ProjectVersion(UUIDPrimaryKey, Base):
    """Instantané complet d'un projet. Jamais modifié, supprimé seulement avec le projet."""

    __tablename__ = "project_versions"
    __table_args__ = (
        enum_check("reason", VersionReason),
        enum_check("step", ProjectStep),
        CheckConstraint("version >= 1", name="version_positive"),
        UniqueConstraint("project_id", "version"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    reason: Mapped[VersionReason] = mapped_column(String(20))
    step: Mapped[ProjectStep | None] = mapped_column(String(10))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
