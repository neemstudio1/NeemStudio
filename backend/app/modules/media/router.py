"""Routes /api/media : toutes passent par l'espace actif (en-tête X-Workspace-Id)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response

from app.core.db import DbSession
from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.media import service
from app.modules.media.schemas import MediaOut, UploadRequest, UploadTarget, UploadTicketOut
from app.modules.media.service import SignedMedia
from app.modules.media.storage import StorageBackend, get_storage
from app.modules.media.tasks import ThumbnailQueue, get_thumbnail_queue

router = APIRouter(prefix="/media", tags=["media"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]
Storage = Annotated[StorageBackend, Depends(get_storage)]
Queue = Annotated[ThumbnailQueue, Depends(get_thumbnail_queue)]


@router.post("/upload-url", response_model=UploadTicketOut, status_code=201)
async def create_upload_url(
    body: UploadRequest, ctx: Writer, db: DbSession, storage: Storage
) -> UploadTicketOut:
    """Crée le média (« uploading ») et renvoie l'URL où le navigateur envoie le fichier."""
    ticket = await service.create_upload(
        db, ctx, storage, kind=body.kind, mime=body.mime, size=body.size, filename=body.filename
    )
    return UploadTicketOut(
        media=MediaOut.of(SignedMedia(ticket.media, None, None, None)),
        upload=UploadTarget(url=ticket.url, method=ticket.method, headers=ticket.headers),
    )


@router.post("/{media_id}/complete", response_model=MediaOut)
async def complete_upload(
    media_id: uuid.UUID,
    ctx: Writer,
    db: DbSession,
    storage: Storage,
    queue: Queue,
    background: BackgroundTasks,
) -> MediaOut:
    """Le fichier est arrivé : vérification, métadonnées, miniature planifiée."""
    media = await service.complete_upload(db, ctx, storage, media_id)
    if media.thumbnail_key is None:
        # Après la réponse, donc après le commit : la tâche trouve le média « ready ».
        background.add_task(queue, media.id)
    [signed] = await service.sign(storage, [media])
    return MediaOut.of(signed)


def _parse_ids(ids: str) -> list[uuid.UUID]:
    try:
        return [uuid.UUID(part) for part in ids.split(",") if part.strip()]
    except ValueError:
        raise AppError("invalid_ids", "Identifiants de médias invalides.", 422) from None


@router.get("", response_model=list[MediaOut])
async def list_media(
    ctx: Reader,
    db: DbSession,
    storage: Storage,
    ids: Annotated[str, Query(description="Identifiants séparés par des virgules")] = "",
) -> list[MediaOut]:
    medias = await service.list_media(db, ctx, _parse_ids(ids))
    return [MediaOut.of(signed) for signed in await service.sign(storage, medias)]


@router.get("/{media_id}", response_model=MediaOut)
async def get_media(media_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage) -> MediaOut:
    media = await service.get_media(db, ctx, media_id)
    [signed] = await service.sign(storage, [media])
    return MediaOut.of(signed)


@router.delete("/{media_id}", status_code=204)
async def delete_media(media_id: uuid.UUID, ctx: Writer, db: DbSession) -> Response:
    await service.delete_media(db, ctx, media_id)
    return Response(status_code=204)
