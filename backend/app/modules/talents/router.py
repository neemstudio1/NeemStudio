"""Routes /api/talents : bibliothèque de talents de l'espace actif (+ talents publics NEEM)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.jobs import tasks
from app.modules.jobs.schemas import JobOut
from app.modules.media.storage import StorageBackend, get_storage
from app.modules.talents import service
from app.modules.talents.rules import TalentTag
from app.modules.talents.schemas import (
    TalentCreate,
    TalentOut,
    TalentSummary,
    TalentUpdate,
    VoiceChoice,
    VoiceOption,
    VoiceSampleOut,
)

router = APIRouter(prefix="/talents", tags=["talents"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]
Storage = Annotated[StorageBackend, Depends(get_storage)]
Config = Annotated[Settings, Depends(get_settings)]


@router.get("")
async def list_talents(
    ctx: Reader,
    db: DbSession,
    storage: Storage,
    tag: TalentTag | None = None,
    q: Annotated[str, Query(max_length=80)] = "",
) -> list[TalentSummary]:
    """Talents publics NEEM et talents de l'espace, filtrés par tag et par recherche."""
    return await service.list_talents(db, ctx, storage, tag=tag, q=q)


@router.post("", status_code=202)
async def create_talent(
    body: TalentCreate, ctx: Writer, db: DbSession, background: BackgroundTasks
) -> JobOut:
    """Crée un talent privé à l'espace (job talent.create, 6 crédits). Suivi en direct par
    job.* ; à la fin, result_id du job est l'id du talent."""
    job = await service.create_talent(db, ctx, body)
    background.add_task(tasks.launch, job)
    return job


@router.get("/{talent_id}")
async def get_talent(
    talent_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage
) -> TalentOut:
    """Fiche complète, avec les adresses signées des images (portrait, vues, expressions)."""
    return await service.get_talent(db, ctx, storage, talent_id)


@router.get("/{talent_id}/voice-sample")
async def voice_sample(
    talent_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage, settings: Config
) -> VoiceSampleOut:
    """Extrait de la voix : généré à la 1re écoute (ElevenLabs), puis réutilisé."""
    return await service.voice_sample(db, ctx, storage, settings, talent_id)


@router.patch("/{talent_id}")
async def update_talent(
    talent_id: uuid.UUID, body: TalentUpdate, ctx: Writer, db: DbSession, storage: Storage
) -> TalentOut:
    """Modifie un talent de l'espace ; un talent public NEEM → 403."""
    return await service.update_talent(db, ctx, storage, talent_id, body)


@router.get("/{talent_id}/voices")
async def voice_options(talent_id: uuid.UUID, ctx: Reader, db: DbSession) -> list[VoiceOption]:
    """Voix proposées à la création du talent, et sa voix actuelle."""
    return await service.voice_options(db, ctx, talent_id)


@router.put("/{talent_id}/voice")
async def choose_voice(
    talent_id: uuid.UUID, body: VoiceChoice, ctx: Writer, db: DbSession, storage: Storage
) -> TalentOut:
    """Change la voix d'un talent de l'espace ; un talent public NEEM → 403."""
    return await service.choose_voice(db, ctx, storage, talent_id, body.voice_id)
