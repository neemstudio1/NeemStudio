import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.modules.jobs.models import Job
from app.modules.jobs.registry import JOB_HANDLERS
from app.modules.jobs.rules import JobStatus


class JobOut(BaseModel):
    """Ce que voit le client : ni `input` (nos prompts), ni nos coûts en dollars."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    kind: str
    title: str
    status: JobStatus
    model_id: uuid.UUID | None
    progress: int
    progress_message: str | None
    error_code: str | None
    error_message: str | None
    attempts: int
    credits_estimated: Decimal
    credits_charged: Decimal
    # Fichiers produits, à lire avec GET /api/media?ids=
    media_ids: list[uuid.UUID]
    # Ce que le job a créé, quand ce n'est pas un média (ex. le talent de talent.create).
    result_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def of(cls, job: Job) -> "JobOut":
        handler = JOB_HANDLERS.get(job.kind)
        fields = {name: getattr(job, name) for name in cls.model_fields if hasattr(job, name)}
        return cls(
            **fields,
            title=job.input.get("title") or (handler.label if handler else job.kind),
            media_ids=(job.output or {}).get("media_ids", []),
            result_id=(job.output or {}).get("result_id"),
        )
