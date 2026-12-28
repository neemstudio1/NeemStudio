"""Routes /api/voices : bibliothèque de voix, commune à tous les espaces."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.media.storage import StorageBackend, get_storage
from app.modules.talents.rules import Gender
from app.modules.voices import service
from app.modules.voices.rules import ACCENT_MAX, VoiceAge, VoiceUse
from app.modules.voices.schemas import VoiceFilters, VoiceOut, VoicePage, VoiceSampleOut

router = APIRouter(prefix="/voices", tags=["voices"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Storage = Annotated[StorageBackend, Depends(get_storage)]
Language = Annotated[str | None, Query(pattern=r"^[a-z]{2,3}$")]


@router.get("")
async def list_voices(
    _: Reader,
    db: DbSession,
    q: Annotated[str, Query(max_length=80)] = "",
    language: Language = None,
    accent: Annotated[str | None, Query(max_length=ACCENT_MAX)] = None,
    african: bool = False,
    gender: Gender | None = None,
    age: VoiceAge | None = None,
    use: VoiceUse | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> VoicePage:
    """Voix proposées, filtrées ; african : tous les accents d'Afrique à la fois."""
    return await service.list_voices(
        db,
        q=q,
        language=language,
        accent=accent,
        african=african,
        gender=gender,
        age=age,
        use=use,
        limit=limit,
        offset=offset,
    )


@router.get("/filters")
async def filters(_: Reader, db: DbSession, language: Language = None) -> VoiceFilters:
    """Langues et accents présents dans la bibliothèque, avec leur nombre de voix."""
    return await service.filters(db, language)


@router.get("/{voice_id}")
async def get_voice(voice_id: uuid.UUID, _: Reader, db: DbSession) -> VoiceOut:
    return await service.get_voice(db, voice_id)


@router.get("/{voice_id}/sample")
async def sample(voice_id: uuid.UUID, _: Reader, db: DbSession, storage: Storage) -> VoiceSampleOut:
    """Adresse signée (1 h) de l'extrait, copié chez nous à la 1re écoute."""
    return await service.sample(db, storage, voice_id)
