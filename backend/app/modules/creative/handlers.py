"""Job script.generate : écrit les versions du script et les 4 hooks (10 à 20 s)."""

import uuid

from app.core.errors import AppError
from app.modules.ai_gateway.errors import ProviderError
from app.modules.ai_gateway.service import get_llm
from app.modules.catalog import service as catalog
from app.modules.creative import generation, service
from app.modules.creative.rules import GENERATE
from app.modules.jobs.registry import JobHandler, Output, register
from app.modules.jobs.rules import MAX_ATTEMPTS
from app.modules.jobs.runner import JobRun
from app.modules.projects.models import Project

RULES_BROKEN = (
    "Les versions proposées ne respectaient pas les règles (prix non confirmé ou allégation "
    "exclue). Relancez la génération."
)
AI_FAILED = "Le script n’a pas pu être écrit. Relancez la génération."


async def generate(run: JobRun) -> Output:
    """Le travail du job, exécuté par le worker après le clic sur « Écrire le script ».

    1. relit le projet et prépare le brief (fiche vérifiée, réglages, rôles du Studio) ;
    2. fait écrire le script par l'IA (generation.write, avec ses contrôles) ;
    3. note le coût réel sur le job, puis enregistre les versions et les hooks.
    Chaque étape met à jour la barre de progression de l'écran (report_progress).
    """
    project_id = uuid.UUID(run.input["project_id"])
    await run.report_progress(10, "Lecture de la fiche produit…")
    async with run.tools.sessions() as db:
        project = await db.get(Project, project_id)
        if project is None or project.workspace_id != run.job.workspace_id or project.deleted_at:
            raise AppError("project_not_found", "Ce projet a été supprimé.", 404)
        brief = await service.brief_of(db, project)
        model = await catalog.llm_of_job(db, run.job.model_id)
    await run.report_progress(30, "Écriture des versions…")
    try:
        written = await generation.write(get_llm(model.provider_ref, run.tools.settings), brief)
    except ProviderError as exc:
        if exc.code == "script_rules":
            raise AppError("script_rules", RULES_BROKEN, 502) from exc
        if exc.retryable and run.job.attempts < MAX_ATTEMPTS:
            raise
        raise AppError("ai_failed", AI_FAILED, 502) from exc
    await run.add_cost(written.cost_usd)
    await run.report_progress(90, "Enregistrement…")
    async with run.tools.sessions() as db, db.begin():
        scripts = await service.save_draft(
            db,
            project_id,
            run.job.workspace_id,
            written.draft,
            kind=brief.kind,
            job_id=run.job.id,
            prompt_version=written.prompt_version,
        )
    return {
        "project_id": str(project_id),
        "versions": len(scripts),
        "model": written.model,
        "prompt_version": written.prompt_version,
    }


register(GENERATE, JobHandler("Écriture du script", generate, timeout_s=120))
