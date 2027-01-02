"""Job render.assemble : assemble le MP4 final sur nos serveurs, sans fournisseur d'IA."""

import asyncio
from threading import Event

from sqlalchemy import select

from app.core.errors import AppError
from app.modules.assembly.engine import Clip, Film, render
from app.modules.assembly.models import Render
from app.modules.assembly.recipe import Recipe
from app.modules.assembly.rules import RENDER_JOB, TIMEOUT_S, USUAL_LOOK, layout_of, output_size
from app.modules.assembly.service import job_changed
from app.modules.jobs.models import Job
from app.modules.jobs.registry import JobHandler, Output, register
from app.modules.jobs.rules import JobStatus
from app.modules.jobs.runner import JobRun, LeaseLostError
from app.modules.media.models import Media
from app.modules.media.probe import UnreadableMediaError
from app.modules.media.rules import MediaKind
from app.modules.media.service import save_generated_media
from app.modules.projects.models import Project


async def assemble(run: JobRun) -> Output:
    async with run.tools.sessions() as db:
        row = await db.scalar(select(Render).where(Render.job_id == run.job.id))
        if row is None:
            raise AppError("render_not_found", "Cet export n’existe plus.", 404)
        if row.media_id:  # worker arrêté juste après l'enregistrement : rien à refaire
            return {"media_ids": [str(row.media_id)]}
        name = await db.scalar(select(Project.name).where(Project.id == row.project_id))
    await run.report_progress(2, "Préparation des vidéos…")
    film = await _film(run, Recipe.model_validate(row.recipe))
    content = await _render(run, film)
    await run.report_progress(96, "Enregistrement…")
    async with run.tools.sessions() as db, db.begin():
        status = await db.scalar(select(Job.status).where(Job.id == run.job.id).with_for_update())
        if status != JobStatus.RUNNING:
            raise LeaseLostError
        media = await save_generated_media(
            db,
            run.tools.storage,
            workspace_id=run.job.workspace_id,
            content=content,
            kind=MediaKind.VIDEO,
            mime="video/mp4",
            original_name=f"{name}.mp4",
        )
        (await db.get_one(Render, row.id)).media_id = media.id
    return {"media_ids": [str(media.id)]}


async def _film(run: JobRun, recipe: Recipe) -> Film:
    """La recette, avec ses fichiers."""
    ids = {s.video_media_id for s in recipe.segments}
    ids |= {s.voice_over_media_id for s in recipe.segments if s.voice_over_media_id}
    if recipe.music:
        ids.add(recipe.music.media_id)
    async with run.tools.sessions() as db:
        medias = list(
            await db.scalars(select(Media).where(Media.id.in_(ids), Media.deleted_at.is_(None)))
        )
    if len(medias) < len(ids):
        raise AppError("media_missing", "Une vidéo ou un son du montage a été supprimé.", 409)
    files = {m.id: await run.tools.storage.read(m.storage_key) for m in medias}
    return Film(
        clips=[
            Clip(
                files[s.video_media_id],
                files[s.voice_over_media_id] if s.voice_over_media_id else None,
                s.cues if recipe.subtitles else [],
                s.shows_cta,
                s.place,
                None if s.volume is None else s.volume / 100,
                s.cta_part,
                (s.text_size or 100) / 100,
            )
            for s in recipe.segments
        ],
        size=output_size(recipe.quality, recipe.ratio),
        layout=layout_of(recipe.ratio),
        style=recipe.subtitle_style,
        font=recipe.subtitle_font,
        cta=recipe.cta,
        cta_place=recipe.cta_place,
        cta_look=recipe.cta_look or USUAL_LOOK,
        music=files[recipe.music.media_id] if recipe.music else None,
        music_volume=recipe.music.volume / 100 if recipe.music else 0,
        video_volume=recipe.video_volume / 100,
        ducks=recipe.music.ducks if recipe.music else True,
    )


async def _render(run: JobRun, film: Film) -> bytes:
    """Assemble dans un fil à part, en suivant son avancement. Job annulé : il s'arrête."""
    done, stop = [0.0], Event()

    def progress(part: float) -> None:
        done[0] = part

    work = asyncio.create_task(asyncio.to_thread(render, film, progress, stop))
    try:
        while not (await asyncio.wait({work}, timeout=1))[0]:
            # Les images d'abord, puis le son (voir engine.render).
            adding = film.music and done[0] >= 0.9
            message = "Ajout de la musique…" if adding else "Assemblage des vidéos…"
            await run.report_progress(round(5 + 90 * done[0]), message)
        return await work
    except UnreadableMediaError as exc:
        raise AppError(
            "media_unreadable", "Une vidéo ou un son du montage est illisible.", 422
        ) from exc
    finally:
        stop.set()


register(
    RENDER_JOB,
    JobHandler(
        "Export de la vidéo",
        assemble,
        timeout_s=TIMEOUT_S,
        ffmpeg=True,
        per_project=1,
        changed=job_changed,
    ),
)
