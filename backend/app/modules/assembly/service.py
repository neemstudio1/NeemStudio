"""Étape Aperçu & Export : les vidéos retenues, mises bout à bout avec textes et musique.

Les réglages sont la saisie de l'étape (project_steps.data, modèle rules.Settings). Un export = un
job (render.assemble), gratuit, et une ligne renders. La recette y est figée au lancement : son
empreinte dit si la vidéo correspond toujours à ce qui est à l'écran.

L'étape se valide seule quand la vidéo du montage actuel est prête (job_changed).
"""

import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext
from app.modules.assembly.captions import Cue, cues, srt
from app.modules.assembly.models import Render
from app.modules.assembly.recipe import Music, Recipe, Segment
from app.modules.assembly.rules import (
    MUSIC_VOLUME,
    RENDER_JOB,
    USUAL_LOOK,
    ExportQuality,
    Settings,
    ShotSettings,
    default_cta,
    export_quality,
    file_name,
    layout_of,
    parts_of,
)
from app.modules.assembly.schemas import (
    ClipOut,
    LayoutOut,
    MontageOut,
    MusicOut,
    RenderOut,
    SettingsOut,
)
from app.modules.casting.service import project_of, steps_of
from app.modules.catalog.models import Studio as CatalogStudio
from app.modules.catalog.rules import ProjectStep
from app.modules.creative.rules import ScriptPart
from app.modules.generation import service as generation
from app.modules.generation.schemas import ShotState
from app.modules.generation.service import Attempt, Take
from app.modules.jobs import service as jobs
from app.modules.jobs.models import Job
from app.modules.jobs.rules import ACTIVE, JobStatus
from app.modules.jobs.schemas import JobOut
from app.modules.media.models import Media
from app.modules.music import service as music_library
from app.modules.music.models import MusicTrack
from app.modules.products.models import Product
from app.modules.projects import workflow
from app.modules.projects.models import Project, ProjectStepRow
from app.modules.projects.rules import ProjectStatus, StepStatus

# ── Lecture ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Clip:
    """La vidéo retenue pour un plan, et ce qu'on y ajoute."""

    take: Take
    video: Media
    voice_over: Media | None
    lines: list[Cue]
    shows_cta: bool


@dataclass(frozen=True, slots=True)
class Montage:
    """Le montage d'un projet, tel qu'il serait exporté maintenant."""

    project: Project
    steps: list[ProjectStepRow]
    studio: generation.Studio
    settings: Settings
    clips: list[Clip]
    music: tuple[MusicTrack, Media] | None

    @property
    def cta_text(self) -> str:
        return (self.settings.cta_text or "").strip() or self.default_cta

    @property
    def default_cta(self) -> str:
        return default_cta(self.project.settings.get("offer"))

    @property
    def problem(self) -> str | None:
        for take in self.studio.takes:
            if take.state is not ShotState.DONE:
                return f"« {take.shot.title} » n’a pas de vidéo à jour : voir l’étape Génération."
        return None if self.clips else "Aucune vidéo à monter."

    @property
    def quality(self) -> ExportQuality:
        return self.settings.quality or export_quality(self.studio.board.quality)

    @property
    def music_volume(self) -> int:
        chosen = self.settings.music_volume
        return MUSIC_VOLUME if chosen is None else chosen

    @property
    def _banner(self) -> list[tuple[int, int] | None]:
        """Quand le bandeau est affiché, dans chaque plan (rules.parts_of)."""
        lengths, chosen = [c.video.duration_ms or 0 for c in self.clips], self.settings.cta_time
        if self.settings.cta and chosen and any(parts := parts_of(chosen, lengths)):
            return parts
        return [
            (0, length) if clip.shows_cta else None
            for clip, length in zip(self.clips, lengths, strict=True)
        ]

    @property
    def recipe(self) -> Recipe:
        """Ce qui serait assemblé maintenant."""
        board, settings = self.studio.board, self.settings
        return Recipe(
            ratio=self.project.ratio,
            quality=self.quality,
            segments=[
                Segment(
                    key=board.part(board.beat(clip.take.shot)),
                    shot_id=clip.take.shot.id,
                    video_media_id=clip.video.id,
                    voice_over_media_id=clip.voice_over.id if clip.voice_over else None,
                    duration_ms=clip.video.duration_ms or 0,
                    cues=clip.lines if own.subtitles else [],
                    shows_cta=part is not None,
                    cta_part=None if part == (0, clip.video.duration_ms) else part,
                    place=own.place if settings.subtitles and own.subtitles else None,
                    text_size=own.text_size
                    if settings.subtitles and own.subtitles and own.text_size != 100
                    else None,
                    volume=None if own.volume == settings.video_volume else own.volume,
                )
                for clip, part in zip(self.clips, self._banner, strict=True)
                for own in [settings.shots.get(clip.take.shot.id, ShotSettings())]
            ],
            video_volume=settings.video_volume,
            music=Music(
                media_id=self.music[1].id,
                volume=self.music_volume,
                ducks=settings.music_ducking,
            )
            if self.music
            else None,
            subtitles=settings.subtitles,
            subtitle_style=settings.subtitle_style,
            subtitle_font=settings.subtitle_font,
            cta=self.cta_text if settings.cta else None,
            cta_place=settings.cta_place if settings.cta else None,
            cta_look=settings.cta_look
            if settings.cta and settings.cta_look != USUAL_LOOK
            else None,
        )


def parse(data: dict[str, Any]) -> Settings:
    """Les réglages envoyés par l'écran (422 s'ils sont invalides)."""
    try:
        return Settings.model_validate(data)
    except ValidationError as exc:
        where = ".".join(str(part) for part in exc.errors()[0]["loc"])
        raise AppError("montage_invalid", f"Réglage du montage refusé : {where}.", 422) from exc


async def read(db: AsyncSession, project: Project) -> Montage:
    studio = await generation.read(db, project)
    steps = studio.board.steps
    settings = parse(workflow.find(steps, ProjectStep.PREVIEW).data)
    parts = {t.shot.id: studio.board.part(studio.board.beat(t.shot)) for t in studio.takes}
    closing = {shot for shot, part in parts.items() if part == ScriptPart.CTA}
    closing = closing or set(list(parts)[-1:])  # sans partie CTA : le dernier plan
    clips = []
    for take in studio.takes:
        kept = next((a for a in take.attempts if a.row.is_selected and a.video), None)
        if kept and kept.video:
            clips.append(_clip(take, kept, kept.video, settings, take.shot.id in closing))
    music = None
    if settings.music_id:
        music = await music_library.find(db, project.workspace_id, settings.music_id)
    return Montage(project, list(steps), studio, settings, clips, music)


def _clip(take: Take, kept: Attempt, video: Media, settings: Settings, shows_cta: bool) -> Clip:
    said, voice = take.shot.text, kept.voice
    fix = settings.captions.get(take.shot.id)
    lines = cues(
        said,
        kept.words,
        (voice.duration_ms or 0) if voice else 0,
        video.duration_ms or 0,
        fix.shown if fix and fix.said == said else None,
    )
    spoken_in_video = bool((kept.job.input.get("voice") or {}).get("on_screen"))
    return Clip(take, video, voice if said and not spoken_in_video else None, lines, shows_cta)


async def _renders(db: AsyncSession, project: Project) -> list[tuple[Render, Job]]:
    """Du plus récent au plus ancien, sans ceux qu'un autre choix a remplacés en route."""
    rows = await db.execute(
        select(Render, Job)
        .join(Job, Job.id == Render.job_id)
        .where(Render.project_id == project.id, Job.status != JobStatus.CANCELLED)
        .order_by(Render.created_at.desc(), Render.id)
    )
    return [(row, job) for row, job in rows]


# ── Réponses ────────────────────────────────────────────────────────────────


async def _view(db: AsyncSession, project: Project) -> MontageOut:
    montage = await read(db, project)
    settings, music, current = montage.settings, montage.music, montage.recipe.hash
    rows = await _renders(db, project)
    kept = set(
        await db.scalars(
            select(Media.id).where(
                Media.id.in_([row.media_id for row, _ in rows if row.media_id]),
                Media.deleted_at.is_(None),
            )
        )
    )
    made = [row.id for row, job in reversed(rows) if job.status == JobStatus.SUCCEEDED]
    versions = {row_id: number for number, row_id in enumerate(made, 1)}
    product = await db.get(Product, project.product_id) if project.product_id else None
    studio = await db.get_one(CatalogStudio, project.studio_id)
    names = (
        product.brand_name if product else None,
        product.name if product else project.name,
        studio.name,
        project.ratio,
    )
    return MontageOut(
        quality=montage.studio.board.quality,
        ratio=project.ratio,
        duration_ms=sum(clip.video.duration_ms or 0 for clip in montage.clips),
        layout=LayoutOut(**asdict(layout_of(project.ratio))),
        clips=[
            ClipOut(
                shot_id=clip.take.shot.id,
                title=clip.take.shot.title,
                part=montage.studio.board.part(montage.studio.board.beat(clip.take.shot)),
                duration_ms=clip.video.duration_ms or 0,
                media_id=clip.video.id,
                voice_media_id=clip.voice_over.id if clip.voice_over else None,
                text=clip.take.shot.text,
                lines=clip.lines,
                shows_cta=clip.shows_cta,
            )
            for clip in montage.clips
        ],
        settings=SettingsOut(
            subtitles=settings.subtitles,
            subtitle_style=settings.subtitle_style,
            cta=settings.cta,
            cta_text=montage.cta_text,
            default_cta=montage.default_cta,
            music=MusicOut(id=music[0].id, title=music[0].title) if music else None,
            music_volume=montage.music_volume,
            default_music_volume=MUSIC_VOLUME,
            music_ducking=settings.music_ducking,
            video_volume=settings.video_volume,
            quality=montage.quality,
        ),
        problem=montage.problem,
        renders=[
            RenderOut(
                id=row.id,
                job=JobOut.of(job),
                media_id=row.media_id if row.media_id in kept else None,
                current=row.recipe_hash == current,
                has_subtitles=any(s["cues"] for s in row.recipe["segments"]),
                version=versions.get(row.id),
                file_name=file_name(*names, version) if (version := versions.get(row.id)) else None,
                created_at=row.created_at,
            )
            for row, job in rows
        ],
    )


async def get_montage(db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID) -> MontageOut:
    """GET /api/projects/{id}/montage."""
    return await _view(db, await project_of(db, ctx, project_id))


async def subtitles(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID, render_id: uuid.UUID
) -> str:
    """Le fichier .srt d'un rendu, calé sur lui même si le montage a changé depuis."""
    project = await project_of(db, ctx, project_id)
    row = await db.scalar(
        select(Render).where(Render.id == render_id, Render.project_id == project.id)
    )
    if row is None:
        raise AppError("render_not_found", "Cet export n’existe plus.", 404)
    return srt((s.duration_ms, s.cues) for s in Recipe.model_validate(row.recipe).segments)


# ── Exporter ────────────────────────────────────────────────────────────────


async def render(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID
) -> tuple[MontageOut, JobOut | None]:
    """POST /api/projects/{id}/render. Gratuit. Sans job : cette vidéo est déjà prête."""
    project = await project_of(db, ctx, project_id, lock=True)
    montage = await read(db, project)
    workflow.ensure_open(montage.steps, workflow.find(montage.steps, ProjectStep.PREVIEW))
    if montage.problem:
        raise AppError("montage_not_ready", montage.problem, 422)
    rows, recipe = await _renders(db, project), montage.recipe
    if any(job.status in ACTIVE for _, job in rows):
        raise AppError("render_running", "Un export est déjà en cours.", 409)
    if await _up_to_date(db, rows, recipe):
        return await _view(db, project), None
    return await _launch(db, project, recipe)


async def quick_render(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID, music_id: uuid.UUID | None
) -> tuple[MontageOut, JobOut | None, list[JobOut]]:
    """POST /api/projects/{id}/quick-render : cette musique, au volume automatique, puis
    l'assemblage. Renvoie aussi les assemblages remplacés."""
    project = await project_of(db, ctx, project_id)
    # Les jobs avant le projet : c'est l'ordre du worker qui termine un export.
    running = await db.scalars(
        select(Job)
        .where(Job.project_id == project.id, Job.kind == RENDER_JOB, Job.status.in_(ACTIVE))
        .with_for_update()
    )
    replaced = []
    for job in running.all():
        await jobs.change_status(db, job, JobStatus.CANCELLED)
        replaced.append(JobOut.of(job))
    project = await project_of(db, ctx, project_id, lock=True)
    steps = await steps_of(db, project)
    row = workflow.find(steps, ProjectStep.PREVIEW)
    workflow.ensure_open(steps, row)
    if music_id and not await music_library.find(db, project.workspace_id, music_id):
        raise AppError("music_not_found", "Cette musique n’existe plus.", 404)
    workflow.reopen(project, steps, ProjectStep.PREVIEW)
    row.data = {
        **row.data,
        "path": "quick",
        "music_id": str(music_id) if music_id else None,
        "music_volume": None,
    }
    row.updated_at = project.updated_at = datetime.now(UTC)
    await db.flush()
    montage = await read(db, project)
    if montage.problem:
        raise AppError("montage_not_ready", montage.problem, 422)
    rows, recipe = await _renders(db, project), montage.recipe
    if any(job.status in ACTIVE for _, job in rows):  # lancé à l'instant par quelqu'un d'autre
        raise AppError("render_running", "Un export est déjà en cours.", 409)
    if await _up_to_date(db, rows, recipe):
        await _exported(db, project, steps)
        return await _view(db, project), None, replaced
    return *await _launch(db, project, recipe), replaced


async def _launch(db: AsyncSession, project: Project, recipe: Recipe) -> tuple[MontageOut, JobOut]:
    job = await jobs.create_job(
        db,
        kind=RENDER_JOB,
        input={},
        workspace_id=project.workspace_id,
        project_id=project.id,
    )
    db.add(
        Render(
            project_id=project.id,
            job_id=job.id,
            recipe=recipe.model_dump(mode="json"),
            recipe_hash=recipe.hash,
        )
    )
    project.updated_at = datetime.now(UTC)
    await db.flush()
    return await _view(db, project), job


async def _up_to_date(db: AsyncSession, rows: list[tuple[Render, Job]], recipe: Recipe) -> bool:
    """Cette recette a déjà son MP4, toujours dans la bibliothèque."""
    ids = [
        row.media_id
        for row, job in rows
        if job.status == JobStatus.SUCCEEDED and row.media_id and row.recipe_hash == recipe.hash
    ]
    found = await db.scalar(
        select(Media.id).where(Media.id.in_(ids), Media.deleted_at.is_(None)).limit(1)
    )
    return found is not None


# ── Avancement du projet ────────────────────────────────────────────────────


async def job_changed(db: AsyncSession, job: Job) -> None:
    """Export prêt : l'étape est validée et le projet exporté, sauf si le montage a changé
    entre-temps."""
    if job.status != JobStatus.SUCCEEDED or job.project_id is None:
        return
    project = await db.scalar(
        select(Project)
        .where(Project.id == job.project_id, Project.deleted_at.is_(None))
        .with_for_update()
    )
    if project is None:
        return
    steps = await steps_of(db, project)
    row = workflow.find(steps, ProjectStep.PREVIEW)
    if row.status == StepStatus.DONE or not workflow.is_open(steps, row):
        return
    made = await db.scalar(select(Render.recipe_hash).where(Render.job_id == job.id))
    if made == (await read(db, project)).recipe.hash:
        await _exported(db, project, steps)


async def _exported(db: AsyncSession, project: Project, steps: list[ProjectStepRow]) -> None:
    workflow.validate(project, steps, ProjectStep.PREVIEW, None, datetime.now(UTC))
    project.status = ProjectStatus.EXPORTED
    await db.flush()


async def missing_for_step(db: AsyncSession, project: Project) -> list[str]:
    """Ce qui manque pour valider l'étape : l'export du montage actuel."""
    recipe = (await read(db, project)).recipe
    done = await _up_to_date(db, await _renders(db, project), recipe)
    return [] if done else ["Exporter la vidéo"]
