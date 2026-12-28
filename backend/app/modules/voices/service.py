"""Bibliothèque de voix : recherche, filtres, extrait à écouter.

Les voix sont communes à tous les espaces. L'extrait vient d'ElevenLabs (gratuit) : il est copié
dans notre stockage à la première écoute, ou quand la voix est choisie dans un projet, puis
réutilisé (media.voice_id, un seul par voix).
"""

import io
import re
import uuid
from collections.abc import Sequence

import httpx
import structlog
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.media import service as media_service
from app.modules.media.models import Media
from app.modules.media.probe import UnreadableMediaError, audio_mime, av_metadata
from app.modules.media.rules import FILE_TYPES, MediaKind, MediaSource, MediaStatus
from app.modules.media.storage import StorageBackend
from app.modules.talents.rules import Gender
from app.modules.voices.models import Voice
from app.modules.voices.rules import AFRICAN_ACCENTS, VoiceAge, VoiceUse
from app.modules.voices.schemas import (
    FilterValue,
    VoiceFilters,
    VoiceOut,
    VoicePage,
    VoiceSampleOut,
)

logger = structlog.get_logger("app.voices")


def _out(voice: Voice) -> VoiceOut:
    return VoiceOut.model_validate(voice, from_attributes=True)


# ── Lecture ─────────────────────────────────────────────────────────────────


async def list_voices(
    db: AsyncSession,
    *,
    q: str = "",
    language: str | None = None,
    accent: str | None = None,
    african: bool = False,
    gender: Gender | None = None,
    age: VoiceAge | None = None,
    use: VoiceUse | None = None,
    limit: int,
    offset: int,
) -> VoicePage:
    """GET /api/voices. Ordre : le mot cherché est dans le nom, puis accents d'Afrique, puis les
    plus populaires."""
    # Le total vient avec les lignes : un seul aller-retour vers la base.
    query = select(Voice, func.count().over()).where(Voice.is_active)
    order = []
    if language:
        # Langue d'origine seulement : une voix brésilienne qui sait parler français n'est pas
        # ce que l'on attend en choisissant « Français ».
        query = query.where(Voice.languages[1] == language)
    if accent:
        query = query.where(Voice.accent == accent)
    if african:
        query = query.where(Voice.accent.in_(AFRICAN_ACCENTS))
    if gender:
        query = query.where(Voice.gender == gender)
    if age:
        query = query.where(Voice.age == age)
    if use:
        query = query.where(Voice.use == use)
    # Chaque mot doit commencer un mot du nom, de la description ou de l'accent (« ali » trouve
    # Alimata, pas « quality »).
    for word in q.split():
        start = rf"\m{re.escape(word)}"
        in_name = Voice.name.regexp_match(start, flags="i")
        query = query.where(
            or_(
                in_name,
                Voice.description.regexp_match(start, flags="i"),
                Voice.accent.regexp_match(start, flags="i"),
            )
        )
        order.append(case((in_name, 0), else_=1))
    order.append(case((Voice.accent.in_(AFRICAN_ACCENTS), 0), else_=1))
    result = await db.execute(
        query.order_by(*order, Voice.popularity.desc(), Voice.id).limit(limit).offset(offset)
    )
    rows = result.tuples().all()
    return VoicePage(items=[_out(voice) for voice, _ in rows], total=rows[0][1] if rows else 0)


async def filters(db: AsyncSession, language: str | None) -> VoiceFilters:
    """GET /api/voices/filters : les langues d'origine, et les accents (de cette langue, si
    donnée)."""
    count = func.count().label("n")
    native = Voice.languages[1]
    languages = await db.execute(
        select(native, count).where(Voice.is_active).group_by(native).order_by(count.desc(), native)
    )
    accents = select(Voice.accent, count).where(Voice.is_active, Voice.accent.is_not(None))
    if language:
        accents = accents.where(native == language)
    rows = await db.execute(accents.group_by(Voice.accent).order_by(count.desc(), Voice.accent))
    return VoiceFilters(
        languages=[FilterValue(value=value, count=n) for value, n in languages.tuples()],
        accents=[FilterValue(value=value or "", count=n) for value, n in rows.tuples()],
    )


async def get_voice(db: AsyncSession, voice_id: uuid.UUID) -> VoiceOut:
    return _out(await _get(db, voice_id))


async def _get(db: AsyncSession, voice_id: uuid.UUID) -> Voice:
    voice = await db.get(Voice, voice_id)
    if voice is None:
        raise AppError("voice_not_found", "Voix introuvable.", 404)
    return voice


async def by_ids(db: AsyncSession, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, VoiceOut]:
    """Ces voix, même retirées depuis : un ancien projet reste lisible."""
    if not ids:
        return {}
    return {v.id: _out(v) for v in await db.scalars(select(Voice).where(Voice.id.in_(ids)))}


async def ensure_available(db: AsyncSession, ids: Sequence[uuid.UUID]) -> None:
    """404 si l'une de ces voix n'existe pas, ou n'est plus proposée."""
    found = await db.scalars(select(Voice.id).where(Voice.id.in_(ids), Voice.is_active))
    if set(ids) - set(found):
        raise AppError("voice_not_found", "Cette voix n’est plus disponible.", 404)


# ── Extrait ─────────────────────────────────────────────────────────────────


async def _stored(db: AsyncSession, voice_id: uuid.UUID) -> Media | None:
    found: Media | None = await db.scalar(select(Media).where(Media.voice_id == voice_id))
    return found


async def _copy(db: AsyncSession, storage: StorageBackend, voice: Voice) -> Media:
    """Copie l'extrait du fournisseur dans notre stockage."""
    failed = AppError("voice_failed", "L’extrait n’a pas pu être chargé. Réessayez.", 502)
    try:
        content, remote_mime = await media_service.download_file(voice.preview_url)
        # Le contenu fait foi : ElevenLabs annonce beaucoup de ses MP3 en « text/plain ».
        mime = media_service.validate_file(
            MediaKind.AUDIO, audio_mime(content) or remote_mime or "", len(content)
        )
        duration_ms = av_metadata(io.BytesIO(content), MediaKind.AUDIO).duration_ms
    except (httpx.HTTPError, AppError, UnreadableMediaError) as exc:
        logger.warning("voice_sample_failed", voice=str(voice.id), error=str(exc)[:200])
        raise failed from exc
    extension = FILE_TYPES[mime].extension
    key = f"system/voices/{voice.id}/sample.{extension}"
    await storage.write(key, content, content_type=mime)
    media = Media(
        workspace_id=None,
        kind=MediaKind.AUDIO,
        status=MediaStatus.READY,
        source=MediaSource.SYSTEM,
        storage_key=key,
        original_name=f"voix.{extension}",
        mime_type=mime,
        size_bytes=len(content),
        duration_ms=duration_ms,
        voice_id=voice.id,
    )
    try:
        async with db.begin_nested():
            db.add(media)
    except IntegrityError:
        # Deux premières écoutes en même temps : la première a déjà rangé l'extrait.
        existing = await _stored(db, voice.id)
        if existing is None:
            raise
        return existing
    return media


async def sample(db: AsyncSession, storage: StorageBackend, voice_id: uuid.UUID) -> VoiceSampleOut:
    """GET /api/voices/{id}/sample : l'extrait, copié chez nous à la 1re écoute."""
    voice = await _get(db, voice_id)
    media = await _stored(db, voice.id) or await _copy(db, storage, voice)
    [signed] = await media_service.sign(storage, [media])
    if signed.url is None:
        raise AppError("voice_failed", "L’extrait est indisponible.", 502)
    return VoiceSampleOut(url=signed.url, mime_type=media.mime_type, duration_ms=media.duration_ms)


async def keep_samples(
    db: AsyncSession, storage: StorageBackend, voice_ids: Sequence[uuid.UUID]
) -> None:
    """Voix choisies dans un projet : garde leur extrait. Un échec n'empêche pas le choix ;
    l'extrait sera copié à la prochaine écoute."""
    for voice_id in voice_ids:
        if await _stored(db, voice_id) is None:
            try:
                await _copy(db, storage, await _get(db, voice_id))
            except (AppError, httpx.HTTPError):
                logger.warning("voice_sample_not_kept", voice=str(voice_id))
