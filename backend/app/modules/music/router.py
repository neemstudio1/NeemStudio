"""Routes /api/music : musiques proposées, et import par le client."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.media.storage import StorageBackend, get_storage
from app.modules.music import service
from app.modules.music.schemas import TrackImport, TrackOut

router = APIRouter(prefix="/music", tags=["music"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]
Storage = Annotated[StorageBackend, Depends(get_storage)]


@router.get("")
async def list_tracks(ctx: Reader, db: DbSession, storage: Storage) -> list[TrackOut]:
    """Musiques de NEEM et de l'espace, avec leur adresse d'écoute (1 h)."""
    return await service.list_tracks(db, ctx, storage)


@router.post("", status_code=201)
async def import_track(body: TrackImport, ctx: Writer, db: DbSession, storage: Storage) -> TrackOut:
    """Ajoute un son déjà envoyé. La date de l'accord sur les droits est gardée."""
    return await service.import_track(db, ctx, storage, body)


@router.delete("/{track_id}", status_code=204)
async def remove_track(track_id: uuid.UUID, ctx: Writer, db: DbSession) -> None:
    """Retire une musique importée. Les vidéos déjà exportées la gardent."""
    await service.remove_track(db, ctx, track_id)
