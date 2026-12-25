"""Bibliothèque de talents : liste, fiche, extrait de voix, modification (talents de l'espace).

Visibles par un espace : les talents publics NEEM (workspace_id NULL) et les siens. Les droits
viennent du rôle du membre dans l'espace ; un talent public n'est jamais modifiable.
"""

import io
import uuid
from collections.abc import Sequence

import structlog
from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext
from app.modules.accounts.permissions import has_permission
from app.modules.ai_gateway.errors import ProviderError
from app.modules.ai_gateway.service import get_tts, wait
from app.modules.media import service as media_service
from app.modules.media.models import Media
from app.modules.media.probe import UnreadableMediaError, av_metadata
from app.modules.media.rules import FILE_TYPES, MediaKind, MediaSource, MediaStatus, canonical_mime
from app.modules.media.storage import StorageBackend
from app.modules.talents.models import Talent
from app.modules.talents.rules import (
    EXPRESSIONS,
    SAMPLE_TEXT,
    SLOT_LABEL,
    VIEWS,
    TalentSlot,
    TalentTag,
)
from app.modules.talents.schemas import (
    SheetImage,
    TalentOut,
    TalentSummary,
    TalentUpdate,
    VoiceSampleOut,
)
from app.modules.talents.seed import storage_key

logger = structlog.get_logger("app.talents")
# Le fournisseur de voix répond directement ; au-delà, l'écoute échoue proprement.
VOICE_TIMEOUT_S = 30


# ── Chargement ──────────────────────────────────────────────────────────────


def _visible(ctx: WorkspaceContext) -> ColumnElement[bool]:
    """Talents publics NEEM + talents de l'espace actif, non supprimés."""
    return or_(
        Talent.workspace_id.is_(None), Talent.workspace_id == ctx.workspace.id
    ) & Talent.deleted_at.is_(None)


async def _get(db: AsyncSession, ctx: WorkspaceContext, talent_id: uuid.UUID) -> Talent:
    talent = await db.scalar(select(Talent).where(Talent.id == talent_id, _visible(ctx)))
    if talent is None:
        raise AppError("talent_not_found", "Talent introuvable.", 404)
    return talent


async def _medias(db: AsyncSession, talent_ids: Sequence[uuid.UUID]) -> list[Media]:
    if not talent_ids:
        return []
    rows = await db.scalars(
        select(Media).where(
            Media.talent_id.in_(talent_ids),
            Media.deleted_at.is_(None),
            Media.status == MediaStatus.READY,
        )
    )
    return list(rows)


async def _urls(storage: StorageBackend, medias: Sequence[Media]) -> dict[uuid.UUID, str | None]:
    """Adresses signées (1 h) des médias, miniature si elle existe."""
    signed = await media_service.sign(storage, medias)
    return {s.media.id: s.thumbnail_url or s.url for s in signed}


def _summary(talent: Talent, portrait: str | None) -> TalentSummary:
    return TalentSummary(
        id=talent.id,
        name=talent.name,
        age=talent.age,
        city=talent.city,
        country=talent.country,
        role_label=talent.role_label,
        tags=[TalentTag(tag) for tag in talent.tags],
        portrait_url=portrait,
        is_public=talent.workspace_id is None,
    )


# ── Lecture ─────────────────────────────────────────────────────────────────


async def list_talents(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    *,
    tag: TalentTag | None,
    q: str,
) -> list[TalentSummary]:
    """GET /api/talents : publics + ceux de l'espace, filtrés par tag et par nom, rôle ou ville."""
    query = select(Talent).where(_visible(ctx))
    if tag is not None:
        query = query.where(Talent.tags.contains([tag.value]))
    if q.strip():
        term = q.strip()
        query = query.where(
            or_(
                Talent.name.icontains(term, autoescape=True),
                Talent.role_label.icontains(term, autoescape=True),
                Talent.city.icontains(term, autoescape=True),
            )
        )
    # Talents de l'espace d'abord, puis les publics, par nom.
    talents = list(await db.scalars(query.order_by(Talent.workspace_id.is_(None), Talent.name)))
    portraits = [
        m for m in await _medias(db, [t.id for t in talents]) if m.talent_slot == "portrait"
    ]
    urls = await _urls(storage, portraits)
    by_talent = {m.talent_id: urls.get(m.id) for m in portraits}
    return [_summary(t, by_talent.get(t.id)) for t in talents]


async def get_talent(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, talent_id: uuid.UUID
) -> TalentOut:
    """GET /api/talents/{id} : la fiche, avec les adresses signées de ses images."""
    talent = await _get(db, ctx, talent_id)
    medias = {m.talent_slot: m for m in await _medias(db, [talent.id])}
    images = [m for slot, m in medias.items() if slot != TalentSlot.VOICE_SAMPLE]
    signed = await media_service.sign(storage, images)
    full = {s.media.talent_slot: s.url for s in signed}  # la fiche montre l'image entière

    def sheet(slots: Sequence[TalentSlot]) -> list[SheetImage]:
        return [
            SheetImage(slot=slot, label=SLOT_LABEL[slot], url=full.get(slot))
            for slot in slots
            if slot in medias
        ]

    summary = _summary(talent, full.get(TalentSlot.PORTRAIT))
    return TalentOut(
        **dict(summary),
        style=talent.style,
        personality=talent.personality,
        languages=list(talent.languages),
        voice_label=talent.voice_label,
        has_voice=bool(talent.voice_id) or TalentSlot.VOICE_SAMPLE in medias,
        views=sheet(VIEWS),
        expressions=sheet(EXPRESSIONS),
        usage_count=0,
        can_edit=not summary.is_public and has_permission(ctx.role, "projects:write"),
    )


# ── Extrait de voix ─────────────────────────────────────────────────────────


def sample_text(talent: Talent) -> tuple[str, str]:
    """Phrase lue par le talent et sa langue : anglais si sa 1re langue est l'anglais."""
    language = "en" if talent.languages and talent.languages[0].upper() == "EN" else "fr"
    first_name = talent.name.split()[0]
    text = SAMPLE_TEXT[language].format(
        name=first_name, role=talent.role_label.lower(), city=talent.city
    )
    return text, language


async def _sample(db: AsyncSession, talent_id: uuid.UUID) -> Media | None:
    found: Media | None = await db.scalar(
        select(Media).where(
            Media.talent_id == talent_id,
            Media.talent_slot == TalentSlot.VOICE_SAMPLE,
            Media.deleted_at.is_(None),
        )
    )
    return found


async def _generate_sample(
    db: AsyncSession, storage: StorageBackend, settings: Settings, talent: Talent
) -> Media:
    """Fait dire la phrase d'extrait par la voix du talent, puis la garde dans media."""
    if not talent.voice_id:
        raise AppError("talent_no_voice", "Ce talent n’a pas encore de voix.", 404)
    text, language = sample_text(talent)
    try:
        provider = get_tts(settings)
        job = await provider.generate(text, talent.voice_id, language=language)
        if not job.is_done:  # les voix répondent d'ordinaire tout de suite
            job = await wait(provider, job, timeout_s=VOICE_TIMEOUT_S, every_s=0.5)
        if job.error or not job.output_urls:
            raise job.error or AppError("voice_failed", "La voix n’a pas pu être générée.", 502)
        file = await provider.download(job.output_urls[0], MediaKind.AUDIO)
    except ProviderError as exc:
        logger.warning("voice_sample_failed", talent=str(talent.id), error=exc.code)
        raise AppError("voice_failed", "La voix n’a pas pu être générée. Réessayez.", 502) from exc
    mime = canonical_mime(file.mime or "audio/mpeg")
    file_type = FILE_TYPES.get(mime)
    if file_type is None or file_type.kind is not MediaKind.AUDIO:
        raise AppError("voice_failed", "La voix reçue est illisible.", 502)
    try:
        duration_ms = av_metadata(io.BytesIO(file.content), MediaKind.AUDIO).duration_ms
    except UnreadableMediaError as exc:
        raise AppError("voice_failed", "La voix reçue est illisible.", 502) from exc
    key = storage_key(talent.id, TalentSlot.VOICE_SAMPLE, file_type.extension)
    await storage.write(key, file.content, content_type=mime)
    media = Media(
        workspace_id=talent.workspace_id,
        kind=MediaKind.AUDIO,
        status=MediaStatus.READY,
        source=MediaSource.SYSTEM if talent.workspace_id is None else MediaSource.GENERATED,
        storage_key=key,
        original_name=f"voix.{file_type.extension}",
        mime_type=mime,
        size_bytes=len(file.content),
        duration_ms=duration_ms,
        talent_id=talent.id,
        talent_slot=TalentSlot.VOICE_SAMPLE,
    )
    try:
        async with db.begin_nested():
            db.add(media)
    except IntegrityError:
        # Deux premières écoutes en même temps : la première a déjà rangé l'extrait.
        existing = await _sample(db, talent.id)
        if existing is None:
            raise
        return existing
    return media


async def voice_sample(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    settings: Settings,
    talent_id: uuid.UUID,
) -> VoiceSampleOut:
    """GET /api/talents/{id}/voice-sample : l'extrait, généré à la 1re écoute puis réutilisé."""
    talent = await _get(db, ctx, talent_id)
    media = await _sample(db, talent.id)
    if media is None:
        media = await _generate_sample(db, storage, settings, talent)
    [signed] = await media_service.sign(storage, [media])
    if signed.url is None:
        raise AppError("voice_failed", "La voix est indisponible.", 502)
    return VoiceSampleOut(url=signed.url, mime_type=media.mime_type, duration_ms=media.duration_ms)


# ── Modification ────────────────────────────────────────────────────────────


async def update_talent(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    talent_id: uuid.UUID,
    changes: TalentUpdate,
) -> TalentOut:
    """PATCH /api/talents/{id} : seulement un talent de l'espace ; un talent public → 403."""
    talent = await _get(db, ctx, talent_id)
    if talent.workspace_id is None:
        raise AppError("talent_public", "Un talent NEEM ne peut pas être modifié.", 403)
    values = changes.model_dump(exclude_unset=True, exclude_none=True)
    if "tags" in values:
        values["tags"] = [TalentTag(tag).value for tag in values["tags"]]
    for name, value in values.items():
        setattr(talent, name, value)
    await db.flush()
    return await get_talent(db, ctx, storage, talent.id)
