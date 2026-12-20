"""Jobs : une ligne par traitement long (image, vidéo, voix, montage…)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check
from app.modules.jobs.rules import JobStatus


class Job(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        enum_check("status", JobStatus),
        # La forme seulement : chaque module ajoute ses types sans migration.
        CheckConstraint(r"kind ~ '^[a-z_]+\.[a-z_]+$'", name="kind"),
        CheckConstraint("progress BETWEEN 0 AND 100", name="progress_range"),
        CheckConstraint("credits_estimated >= 0 AND credits_charged >= 0", name="credits_positive"),
        CheckConstraint(
            "(status IN ('pending', 'running')) = (finished_at IS NULL)", name="finished_at"
        ),
        CheckConstraint(
            "(status IN ('pending', 'running')) = (next_run_at IS NOT NULL)", name="next_run_at"
        ),
        # Un webhook reçu deux fois retrouve le même job.
        UniqueConstraint("provider", "provider_job_id"),
        # Ce que le worker cherche sans cesse : les jobs à reprendre.
        Index(
            "ix_jobs_next_run_at",
            "next_run_at",
            postgresql_where=text("status IN ('pending', 'running')"),
        ),
        Index("ix_jobs_workspace_id_created_at", "workspace_id", "created_at"),
        Index("ix_jobs_project_id_created_at", "project_id", "created_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    # Facultatif : le Lab ou le clonage de voix travaillent hors projet. Projet supprimé : le job
    # reste, avec son coût.
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL")
    )
    # « shot.image » : voir JOB_HANDLERS.
    kind: Mapped[str] = mapped_column(String(40))
    status: Mapped[JobStatus] = mapped_column(String(20), server_default=JobStatus.PENDING.value)
    # RESTRICT : un modèle se désactive, il ne se supprime pas.
    model_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ai_models.id", ondelete="RESTRICT"), index=True
    )

    # Suivi chez l'agrégateur. `provider` est écrit AVANT l'envoi : s'il est rempli sans
    # provider_job_id, la demande est peut-être partie, il ne faut pas la refaire.
    provider: Mapped[str | None] = mapped_column(String(60))
    provider_model: Mapped[str | None] = mapped_column(String(200))
    provider_job_id: Mapped[str | None] = mapped_column(String(255))

    # Interne : peut contenir nos prompts, jamais renvoyé au client.
    input: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    error_code: Mapped[str | None] = mapped_column(String(60))
    # Affichable au client.
    error_message: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    progress: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    progress_message: Mapped[str | None] = mapped_column(String(200))
    # Quand le worker doit (re)prendre ce job. Pendant l'exécution, c'est l'échéance de sa
    # réservation : si le worker meurt, elle passe et un autre reprend.
    next_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    credits_estimated: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default=text("0"))
    credits_charged: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default=text("0"))
    # Tarif public de la demande en cours, utilisé si l'agrégateur n'annonce pas son coût.
    provider_planned_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    # Ce que ce job nous a coûté, relances comprises.
    provider_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))

    # Début de l'essai en cours.
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
