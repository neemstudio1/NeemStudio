"""Étape Génération : une vidéo par plan, à partir des fiches, de la voix et du prompt.

Un essai = un job (shot.video) et une ligne shot_generations. Le job enregistre d'abord la voix du
plan, puis dépose une seule demande vidéo. Il a un seul prix, voix comprise, débité seulement si la
vidéo arrive.

Ce qui part chez le fournisseur est figé au lancement (job.input) : le storyboard ne peut pas
changer sous une génération en cours. `content` en est l'empreinte : si le plan change ensuite, sa
vidéo n'est plus à jour et l'étape n'est plus terminée.

L'étape se valide seule quand chaque plan a une vidéo à jour (settle).
"""

import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.ai_gateway.service import spec_of, video_provider_of
from app.modules.casting import references
from app.modules.casting.service import project_of, steps_of
from app.modules.catalog import service as catalog
from app.modules.catalog.models import AiModel
from app.modules.catalog.rules import ModelKind, PricingUnit, ProjectStep
from app.modules.credits.rules import price
from app.modules.generation.models import ShotGeneration
from app.modules.generation.rules import VIDEO_JOB, Word, seconds_for, speed_for, words_of
from app.modules.generation.schemas import (
    AttemptOut,
    GenerationOut,
    ShotState,
    TakeModel,
    TakeOut,
)
from app.modules.jobs import service as jobs
from app.modules.jobs.models import Job
from app.modules.jobs.rules import ACTIVE, JobStatus
from app.modules.jobs.schemas import JobOut
from app.modules.media.models import Media
from app.modules.media.storage import StorageBackend
from app.modules.projects import workflow
from app.modules.projects.models import Project
from app.modules.projects.rules import ProjectStatus, StepStatus
from app.modules.storyboard import service as storyboard
from app.modules.storyboard import timeline, video_prompt
from app.modules.storyboard.models import Shot
from app.modules.storyboard.rules import fitting, needed_s
from app.modules.storyboard.service import Board, Context
from app.modules.voices.schemas import VoiceOut

# ── Lecture ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Attempt:
    row: ShotGeneration
    job: Job
    voice: Media | None
    # None : pas encore prête, ou supprimée de la bibliothèque.
    video: Media | None

    @property
    def words(self) -> list[Word]:
        return words_of(self.job.input, self.job.output)


@dataclass(slots=True)
class Take:
    """Un plan, ce qu'il enverrait aujourd'hui et ses essais, du plus ancien au plus récent."""

    shot: Shot
    video: video_prompt.Video
    voice: VoiceOut | None
    references: list[video_prompt.Reference]
    content: str
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def last(self) -> Attempt | None:
        return self.attempts[-1] if self.attempts else None

    @property
    def running(self) -> bool:
        return any(a.job.status in ACTIVE for a in self.attempts)

    def outdated(self, attempt: Attempt) -> bool:
        sent = attempt.job.input
        # Filmé muet alors que le personnage doit parler, ou l'inverse.
        spoke = bool((sent.get("voice") or {}).get("on_screen"))
        return sent.get("content") != self.content or spoke != self.video.speaks

    @property
    def state(self) -> ShotState:
        active = next((a.job for a in reversed(self.attempts) if a.job.status in ACTIVE), None)
        if active is not None:
            running = active.status == JobStatus.RUNNING
            return ShotState.RUNNING if running else ShotState.PENDING
        kept = next((a for a in self.attempts if a.row.is_selected and a.video), None)
        if kept is not None:
            return ShotState.OUTDATED if self.outdated(kept) else ShotState.DONE
        return ShotState.FAILED if self.attempts else ShotState.READY


@dataclass(slots=True)
class Studio:
    """Tout ce que l'étape sait d'un projet, lu une fois par demande."""

    board: Board
    context: Context
    takes: list[Take]
    # Modèle qui donne le prix de la voix.
    tts: AiModel | None

    @property
    def to_launch(self) -> list[Take]:
        waiting = (ShotState.READY, ShotState.OUTDATED, ShotState.FAILED)
        return [t for t in self.takes if t.state in waiting]

    @property
    def complete(self) -> bool:
        return bool(self.takes) and all(t.state is ShotState.DONE for t in self.takes)


async def read(db: AsyncSession, project: Project, storage: StorageBackend | None = None) -> Studio:
    board = await storyboard.read(db, project)
    context = await storyboard.context_of(db, storage, board)
    takes = [_take(board, context, shot) for shot in board.shots]
    by_shot = {t.shot.id: t for t in takes}
    rows = (
        await db.execute(
            select(ShotGeneration, Job)
            .join(Job, Job.id == ShotGeneration.job_id)
            .where(ShotGeneration.shot_id.in_(by_shot))
            .order_by(ShotGeneration.attempt)
        )
    ).all()
    ids = {i for row, _ in rows for i in (row.voice_media_id, row.video_media_id) if i}
    medias = {
        m.id: m
        for m in await db.scalars(
            select(Media).where(Media.id.in_(ids), Media.deleted_at.is_(None))
        )
    }
    for row, job in rows:
        by_shot[row.shot_id].attempts.append(
            Attempt(
                row,
                job,
                medias.get(row.voice_media_id) if row.voice_media_id else None,
                medias.get(row.video_media_id) if row.video_media_id else None,
            )
        )
    return Studio(board, context, takes, await catalog.optional_model(db, ModelKind.TTS))


def _take(board: Board, context: Context, shot: Shot) -> Take:
    video = storyboard.video_of(board, context, shot)
    voice = storyboard.voice_of(board, context, shot) if shot.text else None
    joined = video_prompt.joined(context.scene, video)
    sent = {
        "text": shot.text,
        "script": video.script,
        "duration_s": shot.duration_s,
        "camera": video.camera,
        "characters": shot.characters,
        "product": shot.shows_product,
        "voice": str(voice.id) if voice else None,
        "references": [str(r.media_id) for r in joined],
        "quality": board.project.video_quality,
        "ratio": board.project.ratio,
    }
    content = hashlib.sha256(json.dumps(sent, sort_keys=True).encode()).hexdigest()[:32]
    return Take(shot, video, voice, joined, content)


# ── Prix et contrôles ───────────────────────────────────────────────────────


def _length(model: AiModel, take: Take) -> int:
    """Durée demandée : celle du plan, ou la plus courte que le modèle sait faire."""
    return fitting(model.durations_s, take.shot.duration_s)


def _room(model: AiModel, take: Take) -> float:
    """Place pour la voix : la durée demandée, ou moins si le modèle prend une voix plus courte."""
    seconds = _length(model, take)
    longest = spec_of(model.provider_ref).voice.max_s if take.video.speaks else None
    return min(seconds, longest or seconds)


def _recorded(take: Take, room_s: float) -> tuple[Attempt | None, float | None]:
    """L'essai dont la voix peut resservir pour ce plan : le texte et la voix n'ont pas changé, et
    elle y tient. Sinon, la durée en secondes de celle qui était trop longue."""
    too_long = None
    for attempt in reversed(take.attempts):
        media, said = attempt.voice, attempt.job.input.get("voice") or {}
        if media is None or take.voice is None or media.duration_ms is None:
            continue
        if (said.get("id"), said.get("text")) != (str(take.voice.id), take.shot.text):
            continue
        seconds = media.duration_ms / 1000
        speed = speed_for(seconds, room_s)
        # Refusée, elle est à sa vitesse d'origine. Les autres ont pu être accélérées : jamais deux
        # fois.
        original = attempt.job.error_code == "voice_too_long"
        if speed == 1 or (speed and original):
            return attempt, None
        if original and too_long is None:
            too_long = seconds
    return None, too_long


def _needed(take: Take, model: AiModel) -> int | None:
    """Durée à donner au plan pour que la voix déjà enregistrée y tienne ; None : rien à changer."""
    attempt, too_long = _recorded(take, _room(model, take))
    return seconds_for(too_long) if attempt is None and too_long is not None else None


def _prices(studio: Studio, take: Take, model: AiModel) -> tuple[int, int]:
    """Prix de la vidéo et de la voix, tels qu'ils seront débités."""
    seconds = _length(model, take)
    video = price(model.credit_cost, PricingUnit.PER_SECOND, seconds)
    if not take.shot.text or _recorded(take, _room(model, take))[0]:
        return video, 0
    return video, storyboard.unit_cost(studio.tts, chars=len(take.shot.text))


def _problem(studio: Studio, take: Take, model: AiModel) -> str | None:
    """Ce que le fournisseur refuserait, dit avant de lancer."""
    shot = take.shot
    if not model.is_active or model.quality != studio.board.quality:
        return f"{model.name} n’est plus proposé : choisissez un autre modèle."
    if storyboard.too_long(model, shot):
        return storyboard.long_message(model, shot)
    if shot.text and take.voice is None:
        return "Aucune voix pour ce plan : choisissez-la à l’étape Casting."
    if take.voice is not None and not take.voice.is_active:
        return f"La voix {take.voice.name} n’est plus proposée : changez-la à l’étape Casting."
    spec = spec_of(model.provider_ref)
    if needed := _needed(take, model):
        most = min(max(model.durations_s or [needed]), spec.voice.max_s or needed)
        if needed > most:
            return (
                f"La voix dure environ {needed} s, et {model.name} s’arrête à {most:g} s : "
                "choisissez un modèle plus long, ou raccourcissez le texte au Storyboard."
            )
        return f"La voix est trop longue pour ce plan : il lui faut {needed} s."
    if take.video.speaks:
        longest = spec.voice.max_s
        if longest is not None and needed_s(shot.text) > longest:
            return f"{model.name} accepte une voix de {longest:g} s au plus : texte trop long."
        if _length(model, take) < spec.voice.min_s:
            return f"Un plan où l’on parle dure au moins {spec.voice.min_s:g} s avec {model.name}."
    if spec.max_images and len(take.references) > spec.max_images:
        return f"{model.name} accepte {spec.max_images} fiches au plus."
    try:
        video_provider_of(model)
    except AppError as exc:
        return exc.message
    return None


# ── Réponses ────────────────────────────────────────────────────────────────


async def _view(db: AsyncSession, storage: StorageBackend, project: Project) -> GenerationOut:
    studio = await read(db, project, storage)
    ids = {a.job.model_id for t in studio.takes for a in t.attempts if a.job.model_id}
    models = {m.id: m for m in await db.scalars(select(AiModel).where(AiModel.id.in_(ids)))}
    models |= studio.board.models
    spent = await db.scalar(
        select(func.coalesce(func.sum(Job.credits_charged), 0)).where(
            Job.project_id == project.id, Job.kind == VIDEO_JOB
        )
    )
    shots = [_take_out(studio, take, models) for take in studio.takes]
    waiting = {t.shot.id for t in studio.to_launch}
    return GenerationOut(
        quality=studio.board.quality,
        ratio=project.ratio,
        shots=shots,
        done=sum(s.state is ShotState.DONE for s in shots),
        to_launch=len(waiting),
        budget=sum(s.credits for s in shots if s.id in waiting),
        spent=spent or 0,
    )


def _take_out(studio: Studio, take: Take, models: dict[uuid.UUID, AiModel]) -> TakeOut:
    shot, board, last = take.shot, studio.board, take.last
    chosen = models[shot.model_id]
    video, voice = _prices(studio, take, chosen)
    sheets = dict(zip(studio.context.scene.references, studio.context.sheets, strict=True))
    poster = next((sheets[ref].thumbnail_url or sheets[ref].url for ref in take.references), None)
    used = models[last.job.model_id] if last and last.job.model_id else chosen
    return TakeOut(
        id=shot.id,
        position=shot.position,
        title=shot.title,
        part=board.part(board.beat(shot)),
        duration_s=shot.duration_s,
        model=TakeModel(id=used.id, name=used.name),
        state=take.state,
        credits=video + voice,
        voice_credits=voice,
        voice_over=bool(shot.text) and not take.video.speaks,
        problem=_problem(studio, take, chosen),
        needed_s=_needed(take, chosen),
        poster_url=poster,
        job=JobOut.of(last.job) if last else None,
        attempts=[
            AttemptOut(
                id=a.row.id,
                attempt=a.row.attempt,
                model=TakeModel(id=a.job.model_id, name=models[a.job.model_id].name),
                duration_s=a.job.input["duration_s"],
                credits=a.job.credits_charged,
                media_id=a.video.id,
                is_selected=a.row.is_selected,
                outdated=take.outdated(a),
                created_at=a.row.created_at,
            )
            for a in reversed(take.attempts)
            if a.video is not None and a.job.model_id is not None
        ],
    )


async def get_generation(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, project_id: uuid.UUID
) -> GenerationOut:
    """GET /api/projects/{id}/generation."""
    return await _view(db, storage, await project_of(db, ctx, project_id))


# ── Lancer ──────────────────────────────────────────────────────────────────


async def _open(db: AsyncSession, project: Project) -> Studio:
    """Le storyboard est validé, et les fiches du projet sont toujours approuvées."""
    studio = await read(db, project)
    steps = studio.board.steps
    workflow.ensure_open(steps, workflow.find(steps, ProjectStep.GEN))
    if any(s.step == ProjectStep.REFS for s in steps):
        missing = await references.missing_for_refs(db, project)
        if missing:
            raise AppError(
                "references_missing",
                "Avant de lancer : " + ", ".join(m.lower() for m in missing) + ".",
                409,
            )
    return studio


async def launch(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, project_id: uuid.UUID
) -> tuple[GenerationOut, list[JobOut]]:
    """POST /api/projects/{id}/generate : tous les plans sans vidéo à jour. Le budget entier est
    réservé d'un coup : si le solde ne suffit pas (402), rien ne part."""
    project = await project_of(db, ctx, project_id, lock=True)
    studio = await _open(db, project)
    waiting = studio.to_launch
    if not waiting:
        raise AppError("nothing_to_launch", "Chaque plan a déjà sa vidéo.", 409)
    orders = [(take, studio.board.models[take.shot.model_id]) for take in waiting]
    created = await _start(db, studio, orders)
    return await _view(db, storage, project), created


async def regenerate(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    shot_id: uuid.UUID,
    model_id: uuid.UUID | None,
    duration_s: int | None = None,
) -> tuple[GenerationOut, list[JobOut]]:
    """POST /api/shots/{id}/regenerate : un nouvel essai. Les précédents restent consultables.
    `duration_s` : allonge le plan pour que sa voix y tienne, sans rouvrir le Storyboard."""
    project = await _project_of_shot(db, ctx, shot_id)
    studio = await _open(db, project)
    take = _take_of(studio, shot_id)
    model = studio.board.models[take.shot.model_id]
    if model_id is not None:
        model = await storyboard.check_model(db, studio.board, model_id)
    if duration_s is not None and duration_s != take.shot.duration_s:
        if duration_s != _needed(take, model):
            raise AppError("duration_not_needed", "Changez la durée du plan au Storyboard.", 422)
        await storyboard.lengthen(db, take.shot, duration_s)
        studio = await _open(db, project)
        take = _take_of(studio, shot_id)
    last = take.last
    lost = last is not None and last.job.error_code == jobs.RESULT_NOT_SAVED
    if lost and last and last.job.model_id == model.id and not take.outdated(last):
        # La vidéo existe déjà chez le fournisseur : aller la chercher, sans la refaire.
        created = [await jobs.retry_job(db, ctx, last.job.id)]
    else:
        created = await _start(db, studio, [(take, model)])
    return await _view(db, storage, project), created


async def _start(
    db: AsyncSession, studio: Studio, orders: Sequence[tuple[Take, AiModel]]
) -> list[JobOut]:
    for take, model in orders:
        if problem := _problem(studio, take, model):
            raise AppError("shot_not_ready", f"« {take.shot.title} » : {problem}", 422)
    project = studio.board.project
    created = await jobs.create_jobs(
        db,
        [
            jobs.JobSpec(
                VIDEO_JOB,
                order_of(studio, take, model),
                model.id,
                sum(_prices(studio, take, model)),
            )
            for take, model in orders
        ],
        workspace_id=project.workspace_id,
        project_id=project.id,
    )
    for (take, model), job in zip(orders, created, strict=True):
        attempt, _ = _recorded(take, _room(model, take))
        db.add(
            ShotGeneration(
                shot_id=take.shot.id,
                attempt=take.last.row.attempt + 1 if take.last else 1,
                job_id=job.id,
                voice_media_id=attempt.row.voice_media_id if attempt else None,
            )
        )
    project.status, project.updated_at = ProjectStatus.GENERATING, datetime.now(UTC)
    await db.flush()
    return created


def order_of(studio: Studio, take: Take, model: AiModel) -> dict[str, Any]:
    """Ce que le job enverra, figé au lancement."""
    board, context, shot = studio.board, studio.context, take.shot
    recorded, _ = _recorded(take, _room(model, take))
    at, seconds = board.shots.index(shot), _length(model, take)
    video = replace(
        take.video, duration_s=seconds, script=timeline.rescale(take.video.script, seconds)
    )
    return {
        "title": shot.title,
        "shot_id": str(shot.id),
        "prompt": video_prompt.full(
            context.scene,
            video,
            number=at + 1,
            count=len(board.shots),
            previous=studio.takes[at - 1].video if at else None,
            names=storyboard.names_of(model),
        ),
        "reference_ids": [str(ref.media_id) for ref in take.references],
        "duration_s": seconds,
        "ratio": board.project.ratio,
        "quality": board.quality.value,
        "voice": {
            "id": str(take.voice.id),
            "text": shot.text,
            "on_screen": video.speaks,
            "words": recorded.words if recorded else [],
        }
        if take.voice
        else None,
        "content": take.content,
    }


# ── Choisir un essai ────────────────────────────────────────────────────────


async def select_attempt(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    shot_id: uuid.UUID,
    attempt_id: uuid.UUID,
) -> GenerationOut:
    """POST /api/shots/{id}/generations/{id}/select : la vidéo retenue pour le montage."""
    project = await _project_of_shot(db, ctx, shot_id)
    studio = await read(db, project)
    take = _take_of(studio, shot_id)
    attempt = next((a for a in take.attempts if a.row.id == attempt_id), None)
    if attempt is None or attempt.video is None:
        raise AppError("attempt_not_found", "Cette vidéo n’existe plus.", 404)
    if take.outdated(attempt):
        raise AppError(
            "attempt_outdated", "Le plan a changé depuis cette vidéo : régénérez-la.", 409
        )
    await keep(db, attempt.row)
    await settle(db, project)
    return await _view(db, storage, project)


async def keep(db: AsyncSession, row: ShotGeneration) -> None:
    """Retient cet essai à la place du précédent."""
    await db.execute(
        update(ShotGeneration)
        .where(ShotGeneration.shot_id == row.shot_id, ShotGeneration.id != row.id)
        .values(is_selected=False)
    )
    row.is_selected = True
    await db.flush()


async def _project_of_shot(db: AsyncSession, ctx: WorkspaceContext, shot_id: uuid.UUID) -> Project:
    """Le projet de ce plan, verrouillé."""
    project_id = await db.scalar(
        scoped(
            select(Project.id)
            .join(Shot, Shot.project_id == Project.id)
            .where(Shot.id == shot_id, Project.deleted_at.is_(None)),
            ctx,
        )
    )
    if project_id is None:
        raise AppError("shot_not_found", "Ce plan n’existe plus.", 404)
    return await project_of(db, ctx, project_id, lock=True)


def _take_of(studio: Studio, shot_id: uuid.UUID) -> Take:
    """Un plan de la version choisie du script, sans génération en cours."""
    take = next((t for t in studio.takes if t.shot.id == shot_id), None)
    if take is None:
        raise AppError("shot_not_found", "Ce plan n’existe plus.", 404)
    if take.running:
        raise AppError("generation_running", "La vidéo de ce plan est en cours.", 409)
    return take


# ── Avancement du projet ────────────────────────────────────────────────────


async def job_changed(db: AsyncSession, job: Job) -> None:
    """Une génération démarre, finit, échoue ou repart : le projet suit."""
    if job.status == JobStatus.RUNNING or job.project_id is None:
        return
    project = await db.scalar(
        select(Project)
        .where(Project.id == job.project_id, Project.deleted_at.is_(None))
        .with_for_update()
    )
    if project is not None:
        await settle(db, project)


async def settle(db: AsyncSession, project: Project) -> None:
    """Statut du projet, et validation de l'étape quand chaque plan a une vidéo à jour."""
    running = await db.scalar(
        select(Job.id)
        .where(Job.project_id == project.id, Job.kind == VIDEO_JOB, Job.status.in_(ACTIVE))
        .limit(1)
    )
    if running is not None:
        project.status = ProjectStatus.GENERATING
        await db.flush()
        return
    steps = await steps_of(db, project)
    if project.status == ProjectStatus.GENERATING:
        project.status = workflow.status_of(steps)
    row = next((s for s in steps if s.step == ProjectStep.GEN), None)
    waiting = row is not None and row.status != StepStatus.DONE and workflow.is_open(steps, row)
    if waiting and (await read(db, project)).complete:
        workflow.validate(project, steps, ProjectStep.GEN, None, datetime.now(UTC))
    await db.flush()


async def missing_for_step(db: AsyncSession, project: Project) -> list[str]:
    """Ce qui manque pour valider l'étape : une vidéo à jour par plan."""
    return [] if (await read(db, project)).complete else ["Une vidéo pour chaque plan"]
