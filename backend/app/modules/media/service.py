"""Médias : création, fin d'envoi, lecture (URL signées), suppression, médias générés."""

import asyncio
import io
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import db as core_db
from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.media import probe
from app.modules.media.models import Media
from app.modules.media.rules import (
    ACCEPTED_LABELS,
    FILE_TYPES,
    KIND_LABEL,
    MAX_SIZE,
    MediaKind,
    MediaSource,
    MediaStatus,
    canonical_mime,
    human_size,
)
from app.modules.media.storage import StorageBackend

logger = structlog.get_logger("app.media")

UPLOAD_URL_TTL = 15 * 60  # validité de l'URL d'upload (S3 ; Supabase impose 2 h)
READ_URL_TTL = 60 * 60  # validité des URL de lecture renvoyées au frontend
PROBE_URL_TTL = 10 * 60  # URL interne de lecture pour PyAV
MAX_IDS = 100


# ── Règles ──────────────────────────────────────────────────────────────────


def validate_file(kind: MediaKind, mime: str, size: int) -> str:
    """Vérifie type et taille ; renvoie le type MIME canonique, ou lève une erreur claire."""
    canonical = canonical_mime(mime)
    file_type = FILE_TYPES.get(canonical)
    if file_type is None:
        raise AppError(
            "media_type_not_allowed",
            f"Ce type de fichier n’est pas accepté. Formats acceptés : {ACCEPTED_LABELS}.",
            415,
        )
    if file_type.kind != kind:
        raise AppError(
            "media_kind_mismatch",
            f"Un fichier {file_type.label} n’est pas {KIND_LABEL[kind]}.",
            422,
        )
    if size <= 0:
        raise AppError("media_empty", "Le fichier est vide.", 422)
    if size > MAX_SIZE[kind]:
        raise AppError(
            "media_too_large",
            f"Fichier trop lourd ({human_size(size)}). Maximum pour {KIND_LABEL[kind]} : "
            f"{human_size(MAX_SIZE[kind])}.",
            413,
        )
    return canonical


def storage_key(workspace_id: uuid.UUID, kind: MediaKind, media_id: uuid.UUID, mime: str) -> str:
    now = datetime.now(UTC)
    extension = FILE_TYPES[mime].extension
    return f"ws/{workspace_id}/{kind.value}/{now:%Y}/{now:%m}/{media_id}.{extension}"


def thumbnail_key_of(key: str) -> str:
    return f"{key.rsplit('.', 1)[0]}.thumb.webp"


def clean_name(name: str | None) -> str | None:
    """Nom affiché : sans chemin (certains navigateurs l'envoient), 255 caractères au plus."""
    if not name:
        return None
    name = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    return name[:255] or None


# ── Envoi direct (navigateur → stockage) ────────────────────────────────────


@dataclass(frozen=True, slots=True)
class UploadTicket:
    media: Media
    url: str
    method: str
    headers: dict[str, str]


async def create_upload(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    *,
    kind: MediaKind,
    mime: str,
    size: int,
    filename: str | None,
) -> UploadTicket:
    mime = validate_file(kind, mime, size)
    media_id = uuid.uuid4()
    media = Media(
        id=media_id,
        workspace_id=ctx.workspace.id,
        kind=kind,
        status=MediaStatus.UPLOADING,
        source=MediaSource.UPLOAD,
        storage_key=storage_key(ctx.workspace.id, kind, media_id, mime),
        original_name=clean_name(filename),
        mime_type=mime,
        size_bytes=size,
        created_by=ctx.user.id,
    )
    db.add(media)
    await db.flush()
    target = await storage.create_upload_url(
        media.storage_key, content_type=mime, size=size, expires_in=UPLOAD_URL_TTL
    )
    return UploadTicket(media=media, url=target.url, method=target.method, headers=target.headers)


async def get_media(db: AsyncSession, ctx: WorkspaceContext, media_id: uuid.UUID) -> Media:
    """Média de l'espace actif ; 404 s'il n'existe pas, est supprimé ou appartient à un autre."""
    media = await db.scalar(
        scoped(select(Media).where(Media.id == media_id, Media.deleted_at.is_(None)), ctx)
    )
    if media is None:
        raise AppError("media_not_found", "Média introuvable.", 404)
    return media


async def _fail(media: Media, storage: StorageBackend, error: AppError) -> AppError:
    """Marque le média en échec (dans sa propre transaction) et efface le fichier reçu."""
    async with core_db.SessionLocal() as session, session.begin():
        await session.execute(
            update(Media)
            .where(Media.id == media.id, Media.status == MediaStatus.UPLOADING)
            .values(status=MediaStatus.FAILED)
        )
    try:
        await storage.delete([media.storage_key])
    except Exception:
        logger.warning("media_delete_failed", media_id=str(media.id), exc_info=True)
    logger.info("media_rejected", media_id=str(media.id), code=error.code)
    return error


async def read_metadata(
    storage: StorageBackend, kind: MediaKind, mime: str, key: str
) -> probe.Metadata:
    if kind == MediaKind.IMAGE:
        data = await storage.read(key)
        return await asyncio.to_thread(probe.image_metadata, data, mime)
    urls = await storage.create_read_urls([key], expires_in=PROBE_URL_TTL)
    return await asyncio.to_thread(probe.av_metadata, urls[key], kind)


async def complete_upload(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, media_id: uuid.UUID
) -> Media:
    """Fin d'envoi : vérifie le fichier réellement reçu, lit ses métadonnées, passe en ready."""
    media = await get_media(db, ctx, media_id)
    if media.status == MediaStatus.READY:
        return media  # appel répété : sans effet
    if media.status == MediaStatus.FAILED:
        raise AppError("media_failed", "Ce fichier a été refusé. Importez-le de nouveau.", 409)

    info = await storage.stat(media.storage_key)
    if info is None:
        raise AppError("media_not_uploaded", "Le fichier n’est pas encore arrivé.", 409)
    # Supabase ne lie pas l'URL signée à une taille : on revérifie ce qui a vraiment été reçu.
    if info.size > MAX_SIZE[media.kind]:
        raise await _fail(
            media,
            storage,
            AppError(
                "media_too_large",
                f"Fichier trop lourd ({human_size(info.size)}). Maximum pour "
                f"{KIND_LABEL[media.kind]} : {human_size(MAX_SIZE[media.kind])}.",
                413,
            ),
        )
    if info.size != media.size_bytes:
        raise await _fail(
            media,
            storage,
            AppError("media_size_mismatch", "Le fichier reçu ne correspond pas à l’envoi.", 422),
        )
    try:
        metadata = await read_metadata(storage, media.kind, media.mime_type, media.storage_key)
    except probe.UnreadableMediaError as exc:
        logger.info("media_unreadable", media_id=str(media.id), reason=str(exc))
        raise await _fail(
            media,
            storage,
            AppError(
                "media_unreadable",
                "Ce fichier est illisible ou n’est pas du type annoncé.",
                422,
            ),
        ) from None

    media.width, media.height, media.duration_ms = (
        metadata.width,
        metadata.height,
        metadata.duration_ms,
    )
    media.status = MediaStatus.READY
    await db.flush()
    return media


async def delete_media(db: AsyncSession, ctx: WorkspaceContext, media_id: uuid.UUID) -> None:
    media = await get_media(db, ctx, media_id)
    media.deleted_at = datetime.now(UTC)
    media.product_id = media.product_slot = None  # la place se libère
    await db.flush()


# ── Lecture : URL signées ───────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class SignedMedia:
    media: Media
    url: str | None
    thumbnail_url: str | None
    expires_at: datetime | None


async def sign(storage: StorageBackend, medias: Sequence[Media]) -> list[SignedMedia]:
    """URL de lecture (1 h) de l'original et de la miniature des médias prêts."""
    keys = [
        key
        for media in medias
        if media.status == MediaStatus.READY
        for key in (media.storage_key, media.thumbnail_key)
        if key
    ]
    urls = await storage.create_read_urls(keys, expires_in=READ_URL_TTL) if keys else {}
    expires_at = datetime.now(UTC) + timedelta(seconds=READ_URL_TTL)
    return [
        SignedMedia(
            media=media,
            url=urls.get(media.storage_key),
            thumbnail_url=urls.get(media.thumbnail_key) if media.thumbnail_key else None,
            expires_at=expires_at if media.storage_key in urls else None,
        )
        for media in medias
    ]


async def list_media(
    db: AsyncSession, ctx: WorkspaceContext, ids: Sequence[uuid.UUID]
) -> list[Media]:
    """Médias demandés, dans l'ordre demandé ; ceux d'un autre espace sont simplement absents."""
    if len(ids) > MAX_IDS:
        raise AppError("too_many_ids", f"{MAX_IDS} médias au plus par requête.", 422)
    if not ids:
        return []
    rows = await db.scalars(
        scoped(select(Media).where(Media.id.in_(ids), Media.deleted_at.is_(None)), ctx)
    )
    by_id = {media.id: media for media in rows}
    return [by_id[media_id] for media_id in dict.fromkeys(ids) if media_id in by_id]


# ── Médias générés par l'IA (J18-J22) ───────────────────────────────────────

MAX_DOWNLOAD = max(MAX_SIZE.values())


DOWNLOAD_SILENCE_S = 20


async def download_file(
    url: str, headers: dict[str, str] | None = None
) -> tuple[bytes, str | None]:
    """Télécharge un fichier d'un autre site. Le délai vaut entre deux morceaux reçus, pas pour tout
    le fichier : une grosse vidéo passe, un serveur muet est vite abandonné."""
    async with (
        httpx.AsyncClient(timeout=DOWNLOAD_SILENCE_S, follow_redirects=True) as client,
        client.stream("GET", url, headers=headers) as response,
    ):
        response.raise_for_status()
        chunks: list[bytes] = []
        total = 0
        async for chunk in response.aiter_bytes():
            total += len(chunk)
            if total > MAX_DOWNLOAD:
                raise AppError("media_too_large", "Le fichier généré est trop lourd.", 413)
            chunks.append(chunk)
        return b"".join(chunks), response.headers.get("content-type")


async def save_generated_media(
    db: AsyncSession,
    storage: StorageBackend,
    *,
    workspace_id: uuid.UUID,
    content: bytes | str,
    kind: MediaKind,
    mime: str | None = None,
    created_by: uuid.UUID | None = None,
    original_name: str | None = None,
    source: MediaSource = MediaSource.GENERATED,
) -> Media:
    """Enregistre un fichier produit côté serveur (octets, ou URL temporaire d'un fournisseur).

    Le fichier est vérifié comme un import, copié dans notre stockage, puis le média est créé
    directement « ready ». L'appelant planifie la miniature (enqueue_thumbnail) après le commit.
    """
    if isinstance(content, str):
        data, remote_mime = await download_file(content)
        mime = mime or remote_mime
    else:
        data = content
    if not mime:
        raise AppError("media_type_unknown", "Type du fichier généré inconnu.", 422)
    mime = validate_file(kind, mime, len(data))

    if kind == MediaKind.IMAGE:
        metadata = await asyncio.to_thread(probe.image_metadata, data, mime)
    else:
        metadata = await asyncio.to_thread(probe.av_metadata, io.BytesIO(data), kind)

    media_id = uuid.uuid4()
    key = storage_key(workspace_id, kind, media_id, mime)
    await storage.write(key, data, content_type=mime)
    media = Media(
        id=media_id,
        workspace_id=workspace_id,
        kind=kind,
        status=MediaStatus.READY,
        source=source,
        storage_key=key,
        original_name=clean_name(original_name),
        mime_type=mime,
        size_bytes=len(data),
        width=metadata.width,
        height=metadata.height,
        duration_ms=metadata.duration_ms,
        created_by=created_by,
    )
    db.add(media)
    await db.flush()
    return media


# ── Miniatures (exécuté par la tâche Celery make_thumbnail) ─────────────────


async def generate_thumbnail(
    sessions: async_sessionmaker[AsyncSession], storage: StorageBackend, media_id: uuid.UUID
) -> str | None:
    """Crée la miniature WebP (480 px) d'une image ou d'une vidéo prête. Rejouable sans effet."""
    async with sessions() as session:
        media = await session.get(Media, media_id)
        if (
            media is None
            or media.status != MediaStatus.READY
            or media.kind == MediaKind.AUDIO
            or media.thumbnail_key
        ):
            return media.thumbnail_key if media else None
        key, kind = media.storage_key, media.kind

    if kind == MediaKind.IMAGE:
        data = await storage.read(key)
        thumbnail = await asyncio.to_thread(probe.image_thumbnail, data)
    else:
        urls = await storage.create_read_urls([key], expires_in=PROBE_URL_TTL)
        thumbnail = await asyncio.to_thread(probe.video_thumbnail, urls[key])

    thumb_key = thumbnail_key_of(key)
    await storage.write(thumb_key, thumbnail, content_type="image/webp")
    async with sessions() as session, session.begin():
        await session.execute(
            update(Media).where(Media.id == media_id).values(thumbnail_key=thumb_key)
        )
    logger.info("media_thumbnail_ready", media_id=str(media_id))
    return thumb_key
