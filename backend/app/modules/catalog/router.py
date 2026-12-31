"""Routes /api/catalog : lecture pour tout utilisateur connecté, sans espace actif.

Les identifiants dans les URL sont les uuid fixés dans les YAML du catalogue.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.db import DbSession
from app.core.security import AuthenticatedUser
from app.modules.catalog import service
from app.modules.catalog.rules import FormatChannel, ModelKind, StudioCategory, VideoQuality
from app.modules.catalog.schemas import AdFormatOut, AiModelOut, StudioOut
from app.modules.media.storage import StorageBackend, get_storage

router = APIRouter(prefix="/catalog", tags=["catalog"])

Storage = Annotated[StorageBackend, Depends(get_storage)]
Category = Annotated[str | None, Query(max_length=40)]


@router.get("/studios", response_model=list[StudioOut])
async def list_studios(
    _: AuthenticatedUser, db: DbSession, storage: Storage, category: StudioCategory | None = None
) -> list[StudioOut]:
    return await service.list_studios(db, storage, category)


@router.get("/studios/{studio_id}", response_model=StudioOut)
async def get_studio(
    studio_id: uuid.UUID, _: AuthenticatedUser, db: DbSession, storage: Storage
) -> StudioOut:
    return await service.get_studio(db, storage, studio_id)


@router.get("/models", response_model=list[AiModelOut])
async def list_models(
    _: AuthenticatedUser,
    db: DbSession,
    kind: ModelKind | None = None,
    quality: VideoQuality | None = None,
    duration_s: Annotated[
        list[Annotated[int, Query(ge=1, le=120)]] | None,
        Query(max_length=100, description="Répétable : durée de chaque plan vidéo à chiffrer"),
    ] = None,
) -> list[AiModelOut]:
    """Modèles actifs, du plus cher au moins cher ; ceux d'une seule qualité pour la vidéo."""
    return await service.list_models(db, kind, quality, duration_s or [])


@router.get("/formats/meta", response_model=list[AdFormatOut])
async def list_meta_formats(
    _: AuthenticatedUser, db: DbSession, storage: Storage, category: Category = None
) -> list[AdFormatOut]:
    return await service.list_formats(db, storage, FormatChannel.META, category)


@router.get("/formats/social", response_model=list[AdFormatOut])
async def list_social_formats(
    _: AuthenticatedUser, db: DbSession, storage: Storage, category: Category = None
) -> list[AdFormatOut]:
    return await service.list_formats(db, storage, FormatChannel.SOCIAL, category)
