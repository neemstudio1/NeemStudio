"""Job storyboard.breakdown : prépare une vidéo par partie du script (5 à 20 s)."""

import uuid

from app.core.errors import AppError
from app.modules.ai_gateway.errors import ProviderError
from app.modules.ai_gateway.service import get_llm
from app.modules.catalog import service as catalog
from app.modules.jobs.registry import JobHandler, Output, register
from app.modules.jobs.rules import MAX_ATTEMPTS
from app.modules.jobs.runner import JobRun
from app.modules.projects.models import Project
from app.modules.storyboard import breakdown, service
from app.modules.storyboard.rules import BREAKDOWN

AI_FAILED = (
    "L’IA n’a pas pu préparer les vidéos : elles ont été écrites automatiquement, sans frais. "
    "Vérifiez les plans, ou refaites-les."
)


async def split(run: JobRun) -> Output:
    """Lit le script et les références, fait écrire le déroulé de chaque vidéo et les enregistre.

    Si l'IA échoue pour de bon, le code écrit les plans : le client peut continuer. Le job est
    quand même en échec, donc rien n'est débité.
    """
    project_id = uuid.UUID(run.input["project_id"])
    await run.report_progress(10, "Lecture du script…")
    async with run.tools.sessions() as db:
        project = await db.get(Project, project_id)
        if project is None or project.workspace_id != run.job.workspace_id or project.deleted_at:
            raise AppError("project_not_found", "Ce projet a été supprimé.", 404)
        request = await service.request_of(db, project, uuid.UUID(run.input["script_id"]))
        model = await catalog.llm_of_job(db, run.job.model_id)
    await run.report_progress(30, "Préparation des vidéos…")
    try:
        written = await breakdown.write(get_llm(model.provider_ref, run.tools.settings), request)
    except ProviderError as exc:
        if exc.retryable and run.job.attempts < MAX_ATTEMPTS:
            raise
        await _save(run, request, breakdown.simple(request))
        raise AppError("ai_failed", AI_FAILED, 502) from exc
    await run.add_cost(written.cost_usd)
    count = await _save(run, request, written.plans)
    return {
        "project_id": str(project_id),
        "shots": count,
        "model": written.model,
        "prompt_version": written.prompt_version,
    }


async def _save(run: JobRun, request: breakdown.Request, plans: list[breakdown.Plan]) -> int:
    async with run.tools.sessions() as db, db.begin():
        return await service.save_plans(
            db, uuid.UUID(run.input["project_id"]), run.job.workspace_id, request, plans
        )


register(BREAKDOWN, JobHandler("Préparation des vidéos", split, timeout_s=120))
