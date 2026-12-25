"""Routes /api/talents : bibliothèque de talents de l'espace actif (+ talents publics NEEM)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.media.storage import StorageBackend, get_storage
from app.modules.talents import service
from app.modules.talents.rules import TalentTag
from app.modules.talents.schemas import TalentOut, TalentSummary, TalentUpdate, VoiceSampleOut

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
