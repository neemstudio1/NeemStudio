"""Routes des étapes Casting et Références : /api/projects/{id}/cast et …/refs."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends

from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.casting import references, service
from app.modules.casting.rules import RefKind
from app.modules.casting.schemas import (
    CastIn,
    CastStepOut,
    CharacterIn,
    GenerateIn,
    RefsStepOut,
    SetIn,
    VoicesIn,
)
from app.modules.jobs import tasks
from app.modules.jobs.schemas import JobOut
from app.modules.media.storage import StorageBackend, get_storage

router = APIRouter(prefix="/projects/{project_id}", tags=["casting"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]
Storage = Annotated[StorageBackend, Depends(get_storage)]


@router.get("/cast")
async def get_cast(
    project_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage
) -> CastStepOut:
    """Les rôles du Studio, avec le talent et la voix de chacun."""
    return await service.get_cast(db, ctx, storage, project_id)


@router.put("/cast")
async def set_cast(
    project_id: uuid.UUID, body: CastIn, ctx: Writer, db: DbSession, storage: Storage
) -> CastStepOut:
    """{ roles: { clé du rôle: id du talent } } ; null retire le talent du rôle."""
    return await service.set_cast(db, ctx, storage, project_id, body.roles)


@router.put("/cast/voices")
async def set_voices(
    project_id: uuid.UUID, body: VoicesIn, ctx: Writer, db: DbSession, storage: Storage
) -> CastStepOut:
    """{ roles: { clé du rôle: id de la voix } } ; null retire la voix. Possible dès la création
    du projet (depuis l'onglet Audio), tant que le Casting n'est pas validé."""
    return await service.set_voices(db, ctx, storage, project_id, body.roles)


# ── Références ───────────────────────────────────────────────────────────────


@router.get("/refs")
async def get_refs(
    project_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage
) -> RefsStepOut:
    """Les fiches du projet (personnages, produit, taille, décors) et l'état de chaque bloc."""
    return await references.get_refs(db, ctx, storage, project_id)


@router.post("/refs/{kind}/approve")
async def approve(
    project_id: uuid.UUID, kind: RefKind, ctx: Writer, db: DbSession, storage: Storage
) -> RefsStepOut:
    """Approuve un bloc (character, product, scale ou set)."""
    return await references.approve(db, ctx, storage, project_id, kind, approved=True)


@router.delete("/refs/{kind}/approve")
async def unapprove(
    project_id: uuid.UUID, kind: RefKind, ctx: Writer, db: DbSession, storage: Storage
) -> RefsStepOut:
    """Retire l'approbation d'un bloc."""
    return await references.approve(db, ctx, storage, project_id, kind, approved=False)


def _launch(job: JobOut, background: BackgroundTasks) -> JobOut:
    background.add_task(tasks.launch, job)
    return job


@router.post("/refs/character/{role_key}/generate", status_code=202)
async def generate_character(
    project_id: uuid.UUID,
    role_key: str,
    body: CharacterIn,
    ctx: Writer,
    db: DbSession,
    background: BackgroundTasks,
) -> JobOut:
    """Fiche du personnage pour ce projet seulement : autre tenue, ou talent sans fiche."""
    job = await references.start_character(
        db, ctx, project_id, role_key, outfit=body.outfit, model_id=body.model_id
    )
    return _launch(job, background)


@router.delete("/refs/character/{role_key}/sheet")
async def reset_character(
    project_id: uuid.UUID, role_key: str, ctx: Writer, db: DbSession, storage: Storage
) -> RefsStepOut:
    """Reprend la fiche et la tenue d'origine du talent."""
    return await references.reset_character(db, ctx, storage, project_id, role_key)


@router.post("/refs/product/generate", status_code=202)
async def generate_product(
    project_id: uuid.UUID,
    body: GenerateIn,
    ctx: Writer,
    db: DbSession,
    background: BackgroundTasks,
) -> JobOut:
    """Fiche du produit, neuf vues à partir de sa photo ; gardée avec le produit."""
    job = await references.start_product(db, ctx, project_id, model_id=body.model_id)
    return _launch(job, background)


@router.post("/refs/scale/generate", status_code=202)
async def generate_scale(
    project_id: uuid.UUID,
    body: GenerateIn,
    ctx: Writer,
    db: DbSession,
    background: BackgroundTasks,
) -> JobOut:
    """Fiche de taille : demande les fiches personnage et produit approuvées, aucune mesure."""
    job = await references.start_scale(db, ctx, project_id, model_id=body.model_id)
    return _launch(job, background)


@router.post("/refs/places", status_code=202)
async def propose_places(
    project_id: uuid.UUID, ctx: Writer, db: DbSession, background: BackgroundTasks
) -> JobOut:
    """Trois lieux proposés pour le décor, d'après le produit (gratuit)."""
    return _launch(await references.start_places(db, ctx, project_id), background)


@router.post("/refs/outfits", status_code=202)
async def propose_outfits(
    project_id: uuid.UUID, ctx: Writer, db: DbSession, background: BackgroundTasks
) -> JobOut:
    """La tenue de chaque personnage, adaptée au décor, au produit et au script (gratuit)."""
    return _launch(await references.start_outfits(db, ctx, project_id), background)


@router.post("/refs/sets/{position}/generate", status_code=202)
async def generate_set(
    project_id: uuid.UUID,
    position: int,
    body: SetIn,
    ctx: Writer,
    db: DbSession,
    background: BackgroundTasks,
) -> JobOut:
    """Fiche du décor sous six angles, dans le lieu choisi."""
    job = await references.start_set(
        db, ctx, project_id, position, place=body.place, model_id=body.model_id
    )
    return _launch(job, background)
