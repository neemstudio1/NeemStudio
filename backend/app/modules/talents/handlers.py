"""Jobs de création d'un personnage.

- talent.portrait : l'IA écrit la fiche, puis dessine le portrait. Le personnage existe alors, sans
  fiche complète : le client garde ce portrait ou en régénère un autre ;
- talent.sheet : la fiche complète (face, profil, dos, gros plans), à partir du portrait gardé ou
  d'une vraie photo. Le personnage peut alors jouer un rôle.

Le prix du modèle choisi est réservé à la création du job et débité seulement s'il réussit. En cas
d'échec rien n'est enregistré : un portrait déjà obtenu reste en place.
"""

import asyncio
import random
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.ai_gateway.errors import ProviderError
from app.modules.ai_gateway.interfaces import MediaRef
from app.modules.ai_gateway.service import REF_URL_TTL, draw, get_llm, image_provider_of
from app.modules.catalog import service as catalog
from app.modules.catalog.models import AiModel, Studio
from app.modules.jobs.registry import JobHandler, Output, register
from app.modules.jobs.rules import MAX_ATTEMPTS
from app.modules.jobs.runner import JobRun
from app.modules.media.models import Media
from app.modules.media.probe import UnreadableMediaError, image_metadata
from app.modules.media.rules import FILE_TYPES, MediaKind, MediaSource, MediaStatus
from app.modules.media.service import validate_file
from app.modules.projects.models import Project
from app.modules.talents import creation, service
from app.modules.talents.models import Talent
from app.modules.talents.rules import PORTRAIT_JOB, SHEET_JOB, TalentSlot
from app.modules.talents.schemas import TalentCreate

AI_FAILED = "Le personnage n’a pas pu être créé. Relancez la création."
IMAGE_FAILED = "L’image n’a pas pu être générée. Relancez la génération."


@dataclass(frozen=True, slots=True)
class _Image:
    """Une image déjà copiée dans notre stockage, en attente de son média."""

    slot: TalentSlot
    source: MediaSource
    key: str
    mime: str
    size: int
    width: int | None
    height: int | None

    def media(self, talent: Talent, created_by: uuid.UUID | None) -> Media:
        return Media(
            workspace_id=talent.workspace_id,
            kind=MediaKind.IMAGE,
            status=MediaStatus.READY,
            source=self.source,
            storage_key=self.key,
            original_name=f"{self.slot.value}.{FILE_TYPES[self.mime].extension}",
            mime_type=self.mime,
            size_bytes=self.size,
            width=self.width,
            height=self.height,
            created_by=created_by,
            talent_id=talent.id,
            talent_slot=self.slot,
        )


async def _keep(
    run: JobRun,
    talent_id: uuid.UUID,
    slot: TalentSlot,
    content: bytes,
    mime: str | None,
    source: MediaSource = MediaSource.GENERATED,
) -> _Image:
    """Vérifie l'image et la copie dans le stockage privé. Chaque image a sa propre adresse : un
    portrait régénéré ne remplace l'ancien qu'à l'enregistrement."""
    try:
        checked = validate_file(MediaKind.IMAGE, mime or "", len(content))
        metadata = await asyncio.to_thread(image_metadata, content, checked)
    except (AppError, UnreadableMediaError) as exc:
        raise AppError("image_failed", IMAGE_FAILED, 502) from exc
    key = (
        f"ws/{run.job.workspace_id}/talents/{talent_id}/"
        f"{slot.value}-{uuid.uuid4().hex[:8]}.{FILE_TYPES[checked].extension}"
    )
    await run.tools.storage.write(key, content, content_type=checked)
    return _Image(slot, source, key, checked, len(content), metadata.width, metadata.height)


async def _model(run: JobRun) -> AiModel:
    """Le modèle d'images choisi au lancement."""
    async with run.tools.sessions() as db:
        model = await db.get(AiModel, run.job.model_id) if run.job.model_id else None
    if model is None:
        raise AppError("model_not_found", "Modèle d’images introuvable.", 500)
    return model


async def _write(run: JobRun, request: TalentCreate) -> creation.Written:
    """La fiche du personnage, écrite par le modèle de texte le moins cher (non facturé à part)."""
    async with run.tools.sessions() as db:
        studio = None
        if request.project_id is not None:
            studio = (
                await db.execute(
                    select(Studio.name, Studio.casting_prompt)
                    .join(Project, Project.studio_id == Studio.id)
                    .where(
                        Project.id == request.project_id,
                        Project.workspace_id == run.job.workspace_id,
                    )
                )
            ).first()
        writer = await catalog.cheapest_llm(db)
    try:
        written = await creation.write(
            get_llm(writer.provider_ref, run.tools.settings),
            request,
            studio.name if studio else None,
            studio.casting_prompt if studio else None,
        )
    except ProviderError as exc:
        if exc.retryable and run.job.attempts < MAX_ATTEMPTS:
            raise
        raise AppError("ai_failed", AI_FAILED, 502) from exc
    await run.add_cost(written.cost_usd)
    return written


def _apply(talent: Talent, draft: creation.TalentDraft) -> None:
    for name, value in draft.model_dump(exclude={"tags"}).items():
        setattr(talent, name, value)
    talent.tags = [tag.value for tag in draft.tags]


def _user(run: JobRun) -> uuid.UUID | None:
    return uuid.UUID(run.input["user_id"]) if run.input.get("user_id") else None


async def _draft(db: AsyncSession, run: JobRun, *, lock: bool = False) -> Talent:
    """Le personnage en cours de création visé par le job."""
    return await service.get_draft(
        db, run.job.workspace_id, uuid.UUID(run.input["talent_id"]), lock=lock
    )


async def portrait(run: JobRun) -> Output:
    """« Créer le portrait » (nouveau personnage) ou « Régénérer » (talent_id : un autre visage)."""
    known = run.input.get("talent_id")
    request = TalentCreate.model_validate(run.input["request"]) if run.input["request"] else None
    model = await _model(run)
    written = None
    if request is not None:
        await run.report_progress(5, "Écriture de la fiche…")
        written = await _write(run, request)
        identity = written.draft.identity_prompt
    else:
        async with run.tools.sessions() as db:
            identity = (await _draft(db, run)).identity_prompt

    await run.report_progress(30, "Portrait…")
    talent_id = uuid.UUID(known) if known else uuid.uuid4()
    seed = random.randrange(1, 2**31 - 1)
    file, cost = await draw(
        image_provider_of(model, run.tools.settings),
        creation.portrait_prompt(identity),
        ratio=creation.PORTRAIT_RATIO,
        seed=seed,
    )
    await run.add_cost(cost)
    image = await _keep(run, talent_id, TalentSlot.PORTRAIT, file.content, file.mime)

    await run.report_progress(95, "Enregistrement…")
    old: list[str] = []
    async with run.tools.sessions() as db, db.begin():
        if known:
            talent = await _draft(db, run, lock=True)
            previous = await db.scalar(
                select(Media).where(
                    Media.talent_id == talent_id, Media.talent_slot == TalentSlot.PORTRAIT
                )
            )
            if previous is not None:
                old = [key for key in (previous.storage_key, previous.thumbnail_key) if key]
                await db.delete(previous)
        else:
            talent = Talent(id=talent_id, workspace_id=run.job.workspace_id, created_by=_user(run))
            db.add(talent)
        if written is not None:
            _apply(talent, written.draft)
        talent.seed = seed
        await db.flush()
        media = image.media(talent, _user(run))
        db.add(media)
        await db.flush()
    if old:
        await run.tools.storage.delete(old)
    return {
        "result_id": str(talent_id),
        "media_ids": [str(media.id)],
        "prompt_version": written.prompt_version if written else None,
    }


async def sheet(run: JobRun) -> Output:
    """« Garder » : la fiche complète, à partir du portrait. Avec une vraie photo, le personnage est
    créé ici : la photo devient son portrait."""
    model = await _model(run)
    request = (
        TalentCreate.model_validate(run.input["request"]) if run.input.get("request") else None
    )
    images: list[_Image] = []
    draft: creation.TalentDraft | None = None
    if request is not None:
        await run.report_progress(5, "Écriture de la fiche…")
        draft = (await _write(run, request)).draft
        draft.identity_prompt = creation.photo_identity(draft.gender, draft.age)
        identity, outfit = draft.identity_prompt, draft.style
        talent_id, seed = uuid.uuid4(), random.randrange(1, 2**31 - 1)
        async with run.tools.sessions() as db:
            photo = await db.get(Media, request.photo_id)
        if photo is None or photo.workspace_id != run.job.workspace_id:
            raise AppError("media_not_found", "Cette photo n’existe plus.", 404)
        content = await run.tools.storage.read(photo.storage_key)
        copy = await _keep(
            run, talent_id, TalentSlot.PORTRAIT, content, photo.mime_type, MediaSource.UPLOAD
        )
        images.append(copy)
        face = copy.key
    else:
        async with run.tools.sessions() as db:
            talent = await _draft(db, run)
            kept = await db.scalar(
                select(Media.storage_key).where(
                    Media.talent_id == talent.id, Media.talent_slot == TalentSlot.PORTRAIT
                )
            )
        if kept is None:
            raise AppError("portrait_missing", "Ce personnage n’a plus de portrait.", 409)
        face = kept
        identity, outfit = talent.identity_prompt, talent.style
        talent_id, seed = talent.id, talent.seed

    await run.report_progress(25, "Fiche complète…")
    url = (await run.tools.storage.create_read_urls([face], expires_in=REF_URL_TTL))[face]
    file, cost = await draw(
        image_provider_of(model, run.tools.settings),
        creation.sheet_prompt(identity, outfit),
        [MediaRef(url)],
        ratio=creation.SHEET_RATIO,
        seed=seed,
    )
    await run.add_cost(cost)
    images.append(await _keep(run, talent_id, TalentSlot.SHEET, file.content, file.mime))

    await run.report_progress(95, "Enregistrement…")
    async with run.tools.sessions() as db, db.begin():
        if draft is not None:
            talent = Talent(
                id=talent_id,
                workspace_id=run.job.workspace_id,
                seed=seed,
                created_by=_user(run),
                consent_confirmed_at=datetime.fromisoformat(run.input["consent_at"]),
            )
            _apply(talent, draft)
            db.add(talent)
            await db.flush()
        else:
            talent = await _draft(db, run, lock=True)
        medias = [image.media(talent, _user(run)) for image in images]
        db.add_all(medias)
        await db.flush()
    return {"result_id": str(talent_id), "media_ids": [str(media.id) for media in medias]}


register(PORTRAIT_JOB, JobHandler("Portrait du personnage", portrait, timeout_s=600))
register(SHEET_JOB, JobHandler("Fiche du personnage", sheet, timeout_s=600))
