"""Bibliothèque de musiques : celles de NEEM, puis celles importées par l'espace."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext
from app.modules.media import service as medias
from app.modules.media.models import Media
from app.modules.media.rules import MediaKind, MediaStatus
from app.modules.media.storage import StorageBackend
from app.modules.music.models import MusicTrack
from app.modules.music.rules import IMPORT_MAX_S
from app.modules.music.schemas import TrackImport, TrackOut


def _usable(workspace_id: uuid.UUID) -> ColumnElement[bool]:
    """Musique proposée à cet espace, avec un fichier lisible."""
    return and_(
        MusicTrack.is_active,
        or_(MusicTrack.workspace_id.is_(None), MusicTrack.workspace_id == workspace_id),
        Media.status == MediaStatus.READY,
        Media.deleted_at.is_(None),
    )


async def find(
    db: AsyncSession, workspace_id: uuid.UUID, track_id: uuid.UUID
) -> tuple[MusicTrack, Media] | None:
    row = await db.execute(
        select(MusicTrack, Media)
        .join(Media, Media.id == MusicTrack.media_id)
        .where(MusicTrack.id == track_id, _usable(workspace_id))
    )
    found = row.one_or_none()
    return (found[0], found[1]) if found else None


async def list_tracks(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend
) -> list[TrackOut]:
    """GET /api/music. Les musiques importées d'abord, la plus récente en tête."""
    rows = await db.execute(
        select(MusicTrack, Media)
        .join(Media, Media.id == MusicTrack.media_id)
        .where(_usable(ctx.workspace.id))
        .order_by(
            MusicTrack.workspace_id.is_(None),
            MusicTrack.rights_confirmed_at.desc(),
            MusicTrack.title,
        )
    )
    found = [(track, media) for track, media in rows]
    signed = await medias.sign(storage, [media for _, media in found])
    return [
        _out(track, media, file.url) for (track, media), file in zip(found, signed, strict=True)
    ]


async def import_track(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, body: TrackImport
) -> TrackOut:
    """POST /api/music : un son déjà envoyé devient une musique de l'espace."""
    if not body.rights_confirmed:
        raise AppError(
            "music_rights",
            "Confirmez d’abord que vous avez le droit d’utiliser cette musique dans une publicité.",
            422,
        )
    media = await medias.get_media(db, ctx, body.media_id)
    if media.kind != MediaKind.AUDIO or media.status != MediaStatus.READY:
        raise AppError("music_invalid", "Ce fichier n’est pas une musique.", 422)
    if (media.duration_ms or 0) > IMPORT_MAX_S * 1000:
        raise AppError(
            "music_too_long", f"Une musique dure {IMPORT_MAX_S // 60} minutes au plus.", 422
        )
    track = await db.scalar(select(MusicTrack).where(MusicTrack.media_id == media.id))
    if track is None:
        track = MusicTrack(workspace_id=ctx.workspace.id, media_id=media.id)
        db.add(track)
    track.title, track.is_active = body.title.strip() or "Ma musique", True
    track.rights_confirmed_at = datetime.now(UTC)
    await db.flush()
    [signed] = await medias.sign(storage, [media])
    return _out(track, media, signed.url)


async def remove_track(db: AsyncSession, ctx: WorkspaceContext, track_id: uuid.UUID) -> None:
    """DELETE /api/music/{id} : seulement une musique importée par cet espace."""
    track = await db.scalar(
        select(MusicTrack).where(
            MusicTrack.id == track_id,
            MusicTrack.workspace_id == ctx.workspace.id,
            MusicTrack.is_active,
        )
    )
    if track is None:
        raise AppError("music_not_found", "Cette musique n’existe plus.", 404)
    track.is_active = False
    await db.flush()


def _out(track: MusicTrack, media: Media, url: str | None) -> TrackOut:
    return TrackOut(
        id=track.id,
        title=track.title,
        mood=track.mood,
        duration_ms=media.duration_ms or 0,
        url=url,
        is_imported=track.workspace_id is not None,
    )
