"""Jobs d'images de l'étape Références : packshot propre, talent avec le produit, décor.

Le moteur dépose la demande chez le fournisseur puis la suit sans occuper le worker
(Submission) ; finish() range l'image dans media et media_references. Prix réservé à la
création du job, débité seulement si l'image est produite.
"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.ai_gateway.interfaces import JobProvider, ProviderJob
from app.modules.ai_gateway.service import get_image_provider, media_refs, save_outputs
from app.modules.casting import references, service
from app.modules.casting.rules import PACKSHOT, SET_IMAGE, TALENT_PRODUCT
from app.modules.jobs.registry import JobHandler, Output, Submission, register
from app.modules.jobs.runner import JobRun
from app.modules.media.models import Media
from app.modules.media.rules import MediaKind
from app.modules.products import service as products
from app.modules.products.models import Product
from app.modules.projects.models import Project
from app.modules.talents.models import Talent
from app.modules.talents.rules import TalentSlot


async def _project(db: AsyncSession, run: JobRun) -> Project:
    project = await db.get(Project, uuid.UUID(run.input["project_id"]))
    if project is None or project.workspace_id != run.job.workspace_id or project.deleted_at:
        raise AppError("project_not_found", "Ce projet a été supprimé.", 404)
    return project


async def _medias(db: AsyncSession, ids: list[uuid.UUID]) -> list[Media]:
    if not ids:
        return []
    found = {m.id: m for m in await db.scalars(select(Media).where(Media.id.in_(ids)))}
    return [found[i] for i in ids if i in found]


async def draw(run: JobRun) -> Submission:
    """Prépare la demande : le prompt (règles + demande + consignes du Studio) et les images de
    référence (photos du produit, portrait du talent), lisibles par le fournisseur."""
    kind, position = run.job.kind, run.input.get("position")
    async with run.tools.sessions() as db:
        project = await _project(db, run)
        studio, profile = await service.profile_of(db, project)
        product = await db.get(Product, project.product_id) if project.product_id else None
        photos = await _medias(
            db, (await products.photo_ids(db, product.id))[:3] if product else []
        )
        cast = sorted(await service.cast_rows(db, project.id), key=lambda c: c.created_at)
        talent = await db.get(Talent, cast[0].talent_id) if cast else None
        portrait = None
        if talent is not None:
            portrait = await db.scalar(
                select(Media).where(
                    Media.talent_id == talent.id, Media.talent_slot == TalentSlot.PORTRAIT
                )
            )
        if run.job.model_id is None:
            raise AppError("model_not_found", "Modèle d’images introuvable.", 500)
        provider = await get_image_provider(db, run.job.model_id, run.tools.settings)

    seed: int | None = None
    refs_of: list[Media] = []
    request: dict[str, Any] = {"product": product.name if product else None}
    ratio: str = project.ratio
    if kind == PACKSHOT:
        refs_of, ratio = photos, references.PACKSHOT_RATIO
    elif kind == TALENT_PRODUCT:
        if talent is None:
            raise AppError("cast_missing", "Attribuez d’abord un talent.", 422)
        refs_of = ([portrait] if portrait else []) + photos
        request["identity"] = f"{talent.identity_prompt}, tenue : {talent.style}"
        seed = talent.seed
    else:
        if position is None or not 0 <= int(position) < len(profile.settings):
            raise AppError("set_not_found", "Ce décor n’existe plus dans ce Studio.", 404)
        request = {"setting": profile.settings[int(position)].label}
        request["city"] = talent.city if talent else None
    text = references.prompt(references.ask(kind, **request), studio.name, studio.references_prompt)
    refs = await media_refs(run.tools.storage, refs_of)
    await run.report_progress(10, "Envoi au modèle d’images…")
    return Submission(
        provider, lambda: provider.generate(text, refs, ratio=str(ratio), n=1, seed=seed)
    )


async def finish(
    run: JobRun, db: AsyncSession, provider: JobProvider, result: ProviderJob
) -> Output:
    """L'image est prête : elle devient un média de l'espace et une référence du projet."""
    user = uuid.UUID(run.input["user_id"]) if run.input.get("user_id") else None
    medias = await save_outputs(
        db,
        run.tools.storage,
        provider,
        result,
        workspace_id=run.job.workspace_id,
        kind=MediaKind.IMAGE,
        created_by=user,
    )
    position = run.input.get("position")
    ref = await service.save_generated(
        db,
        project_id=uuid.UUID(run.input["project_id"]),
        kind=run.job.kind,
        position=int(position) if position is not None else None,
        media=medias[0],
        label=run.input.get("label") or "Image",
        created_by=user,
    )
    return {"media_ids": [str(m.id) for m in medias], "result_id": str(ref.id)}


for _kind, _label in (
    (PACKSHOT, "Packshot du produit"),
    (TALENT_PRODUCT, "Talent avec le produit"),
    (SET_IMAGE, "Image du décor"),
):
    register(_kind, JobHandler(_label, draw, finish=finish, timeout_s=600))
