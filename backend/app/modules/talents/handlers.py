"""Job talent.create : crée un talent privé à l'espace (fiche, portrait, 4 vues, 3 voix).

6 crédits, réservés à la création du job et débités seulement s'il réussit : en cas d'échec,
rien n'est enregistré (ni talent, ni média) et la réservation est rendue.
"""

import asyncio
import random
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.ai_gateway.errors import ProviderError
from app.modules.ai_gateway.interfaces import Download, ImageProvider, MediaRef
from app.modules.ai_gateway.service import (
    REF_URL_TTL,
    draw,
    get_llm,
    image_provider_of,
)
from app.modules.catalog import service as catalog
from app.modules.catalog.models import Studio
from app.modules.catalog.rules import ModelKind
from app.modules.jobs.registry import JobHandler, Output, register
from app.modules.jobs.rules import MAX_ATTEMPTS
from app.modules.jobs.runner import JobRun
from app.modules.media.models import Media
from app.modules.media.probe import UnreadableMediaError, image_metadata
from app.modules.media.rules import FILE_TYPES, MediaKind, MediaSource, MediaStatus
from app.modules.media.service import validate_file
from app.modules.projects.models import Project
from app.modules.talents import creation
from app.modules.talents.models import Talent
from app.modules.talents.rules import CREATE, VIEWS, TalentSlot
from app.modules.talents.schemas import TalentCreate
from app.modules.talents.seed import VOICE_PROVIDER, storage_key

AI_FAILED = "Le talent n’a pas pu être créé. Relancez la création : rien n’a été débité."
IMAGE_FAILED = "Une image du talent n’a pas pu être générée. Relancez la création."


async def _studio_prompt(
    db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID | None
) -> tuple[str | None, str | None]:
    """Nom et consignes de casting du Studio du projet d'où vient la demande (s'il y en a un)."""
    if project_id is None:
        return None, None
    row = (
        await db.execute(
            select(Studio.name, Studio.casting_prompt)
            .join(Project, Project.studio_id == Studio.id)
            .where(Project.id == project_id, Project.workspace_id == workspace_id)
        )
    ).first()
    return (row.name, row.casting_prompt) if row else (None, None)


class _Image:
    """Une image générée, déjà copiée dans notre stockage, en attente de son média."""

    def __init__(self, slot: TalentSlot, key: str, mime: str, file: Download) -> None:
        self.slot, self.key, self.mime, self.size = slot, key, mime, len(file.content)
        self.width, self.height = self._dimensions(file.content, mime)

    @staticmethod
    def _dimensions(data: bytes, mime: str) -> tuple[int | None, int | None]:
        try:
            metadata = image_metadata(data, mime)
        except UnreadableMediaError as exc:
            raise AppError("image_failed", IMAGE_FAILED, 502) from exc
        return metadata.width, metadata.height

    def media(self, talent: Talent, created_by: uuid.UUID | None) -> Media:
        return Media(
            workspace_id=talent.workspace_id,
            kind=MediaKind.IMAGE,
            status=MediaStatus.READY,
            source=MediaSource.GENERATED,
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


async def _keep(run: JobRun, talent_id: uuid.UUID, slot: TalentSlot, file: Download) -> _Image:
    """Vérifie l'image reçue et la copie dans le stockage privé, à l'adresse du talent."""
    try:
        mime = validate_file(MediaKind.IMAGE, file.mime or "", len(file.content))
    except AppError as exc:
        raise AppError("image_failed", IMAGE_FAILED, 502) from exc
    key = storage_key(talent_id, slot, FILE_TYPES[mime].extension)
    image = await asyncio.to_thread(_Image, slot, key, mime, file)
    await run.tools.storage.write(image.key, file.content, content_type=mime)
    return image


async def create(run: JobRun) -> Output:
    """Le travail du job, lancé par « Créer un talent · 6 crédits ».

    1. l'IA écrit la fiche (creation.write) ;
    2. le modèle d'images dessine le portrait avec une graine fixe, puis les 4 vues de la fiche
       personnage avec le portrait comme référence ;
    3. on propose 3 voix proches (la 1re devient sa voix, modifiable ensuite) ;
    4. le talent et ses médias sont enregistrés ensemble, à la toute fin.
    """
    request = TalentCreate.model_validate(run.input["request"])
    workspace_id = run.job.workspace_id
    user_id = uuid.UUID(run.input["user_id"]) if run.input.get("user_id") else None
    settings = run.tools.settings

    await run.report_progress(5, "Écriture de la fiche…")
    async with run.tools.sessions() as db:
        studio, prompt = await _studio_prompt(db, workspace_id, request.project_id)
        writer = await catalog.cheapest_llm(db)
        model = await catalog.pick_model(db, ModelKind.IMAGE)
        editor = await catalog.pick_model(db, ModelKind.IMAGE_EDIT)
    try:
        written = await creation.write(
            get_llm(writer.provider_ref, settings), request, studio, prompt
        )
    except ProviderError as exc:
        if exc.retryable and run.job.attempts < MAX_ATTEMPTS:
            raise
        raise AppError("ai_failed", AI_FAILED, 502) from exc
    await run.add_cost(written.cost_usd)
    draft = written.draft

    provider: ImageProvider = image_provider_of(model, settings)
    # Les vues partent du portrait : il faut un modèle qui accepte une image de référence.
    view_provider: ImageProvider = image_provider_of(editor, settings)
    talent_id = uuid.uuid4()
    seed = random.randrange(1, 2**31 - 1)
    await run.report_progress(25, "Portrait…")
    file, cost = await draw(
        provider,
        creation.portrait_prompt(draft),
        ratio=creation.ratio_of(TalentSlot.PORTRAIT),
        seed=seed,
    )
    await run.add_cost(cost)
    images = [await _keep(run, talent_id, TalentSlot.PORTRAIT, file)]
    portrait_url = (
        await run.tools.storage.create_read_urls([images[0].key], expires_in=REF_URL_TTL)
    )[images[0].key]

    for number, slot in enumerate(VIEWS):
        await run.report_progress(40 + number * 12, f"Fiche personnage ({number + 1}/4)…")
        file, cost = await draw(
            view_provider,
            creation.view_prompt(draft, slot),
            [MediaRef(portrait_url)],
            ratio=creation.ratio_of(slot),
            seed=seed,
        )
        await run.add_cost(cost)
        images.append(await _keep(run, talent_id, slot, file))

    voices = creation.propose_voices(draft.gender, draft.age, creation.language_of(draft.languages))
    await run.report_progress(95, "Enregistrement…")
    async with run.tools.sessions() as db, db.begin():
        talent = Talent(
            id=talent_id,
            workspace_id=workspace_id,
            name=draft.name,
            age=draft.age,
            city=draft.city,
            country=draft.country,
            role_label=draft.role_label,
            style=draft.style,
            personality=draft.personality,
            languages=list(draft.languages),
            tags=[tag.value for tag in draft.tags],
            identity_prompt=draft.identity_prompt,
            seed=seed,
            voice_provider=VOICE_PROVIDER if voices else None,
            voice_id=voices[0].id if voices else None,
            voice_label=voices[0].label if voices else None,
            created_by=user_id,
        )
        db.add(talent)
        await db.flush()
        medias = [image.media(talent, user_id) for image in images]
        db.add_all(medias)
        await db.flush()
    return {
        "result_id": str(talent_id),
        "media_ids": [str(media.id) for media in medias],
        "voices": [voice.id for voice in voices],
        "model": written.model,
        "image_model": str(model.id),
        "prompt_version": written.prompt_version,
    }


register(CREATE, JobHandler("Création d’un talent", create, timeout_s=900))
