"""Job shot.video : la voix d'un plan, puis sa vidéo.

La voix est enregistrée en base avant la demande de vidéo : un nouvel essai après une panne ne la
repaie pas. Un peu trop longue, elle est accélérée pour tenir dans le plan ; beaucoup trop longue,
elle est gardée et le job s'arrête avant la vidéo, la partie chère.
"""

import asyncio
import io
import math
import random
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.ai_gateway.errors import ProviderError, ProviderFailed, ProviderTimeout
from app.modules.ai_gateway.interfaces import (
    Download,
    JobProvider,
    MediaRef,
    ProviderJob,
    TTSProvider,
)
from app.modules.ai_gateway.service import (
    get_tts,
    media_refs,
    save_outputs,
    spec_of,
    video_provider_of,
    wait,
)
from app.modules.catalog.models import AiModel
from app.modules.generation.models import ShotGeneration
from app.modules.generation.rules import (
    MAX_PARALLEL,
    TIMEOUT_S,
    VIDEO_JOB,
    VOICE_MIN_S,
    VOICE_WAITS_S,
    Word,
    moved,
    speed_for,
    words_of,
)
from app.modules.generation.service import job_changed, keep
from app.modules.jobs.registry import JobHandler, Output, Submission, register
from app.modules.jobs.runner import JobRun
from app.modules.media.models import Media
from app.modules.media.probe import UnreadableMediaError, av_metadata
from app.modules.media.rules import MediaKind
from app.modules.media.service import save_generated_media
from app.modules.media.sound import lengthened, quickened, trimmed
from app.modules.voices.models import Voice


async def _row(db: AsyncSession, run: JobRun) -> ShotGeneration | None:
    """L'essai de ce job ; None si le plan a été supprimé entre-temps."""
    row: ShotGeneration | None = await db.scalar(
        select(ShotGeneration).where(ShotGeneration.job_id == run.job.id)
    )
    return row


async def shoot(run: JobRun) -> Submission:
    order = run.input
    await run.report_progress(3, "Préparation…")
    wanted = [uuid.UUID(i) for i in order["reference_ids"]]
    async with run.tools.sessions() as db:
        row = await _row(db, run)
        if row is None:
            raise AppError("shot_not_found", "Ce plan a été supprimé.", 404)
        model = await db.get_one(AiModel, run.job.model_id)
        found = {
            m.id: m
            for m in await db.scalars(
                select(Media).where(Media.id.in_(wanted), Media.deleted_at.is_(None))
            )
        }
        recorded = await db.get(Media, row.voice_media_id) if row.voice_media_id else None
    if len(found) < len(set(wanted)):
        raise AppError("reference_missing", "Une fiche de référence a été supprimée.", 409)
    # Avant de payer la voix : le modèle vidéo est-il joignable ?
    provider = video_provider_of(model, run.tools.settings)
    said = order["voice"]
    joined = bool(said and said["on_screen"])
    longest = spec_of(model.provider_ref).voice.max_s if joined else None
    if said:
        room = min(order["duration_s"], longest or order["duration_s"])
        recorded = await _voice(run, row.id, recorded, room)

    storage = run.tools.storage
    images = await media_refs(storage, [found[i] for i in wanted])
    voice = None
    if joined and recorded is not None:
        [file] = await media_refs(storage, [recorded])
        voice = MediaRef(file.url, (recorded.duration_ms or 0) / 1000)
    await run.report_progress(8, "Envoi de la vidéo…")
    return Submission(
        provider,
        lambda: provider.generate(
            order["prompt"],
            images,
            voice,
            duration_s=order["duration_s"],
            ratio=order["ratio"],
            resolution=order["quality"],
        ),
    )


# ── Voix ────────────────────────────────────────────────────────────────────


async def _voice(run: JobRun, row_id: uuid.UUID, recorded: Media | None, room_s: float) -> Media:
    """La voix du plan, à la bonne durée : celle déjà enregistrée, sinon une nouvelle."""
    if recorded is not None:
        seconds = (recorded.duration_ms or 0) / 1000
        if speed_for(seconds, room_s) == 1:
            return recorded
        sound = Download(await run.tools.storage.read(recorded.storage_key), recorded.mime_type)
        words = words_of(run.input, run.job.output)
    else:
        await run.report_progress(5, "Enregistrement de la voix…")
        sound, seconds, words = await _say(run, run.input["voice"])
    speed = speed_for(seconds, room_s)
    if speed != 1:
        content, seconds, cut_s = await asyncio.to_thread(trimmed, sound.content)
        sound, speed = Download(content, "audio/wav"), speed_for(seconds, room_s)
        words = moved(words, cut_s)
    if speed is None:
        # Gardée : le plan allongé la reprendra, sans la repayer.
        if recorded is None:
            await _keep_voice(run, row_id, sound, words)
        raise AppError(
            "voice_too_long",
            f"La voix dure {math.ceil(seconds)} s, pour {room_s:g} s au plus. Allongez ce plan, ou "
            "raccourcissez son texte au Storyboard.",
            422,
        )
    if speed > 1:
        sound = Download(await asyncio.to_thread(quickened, sound.content, speed), "audio/wav")
        words = moved(words, speed=speed)
    elif seconds < VOICE_MIN_S:
        sound = Download(
            await asyncio.to_thread(lengthened, sound.content, VOICE_MIN_S), "audio/wav"
        )
    return await _keep_voice(run, row_id, sound, words)


async def _keep_voice(run: JobRun, row_id: uuid.UUID, sound: Download, words: list[Word]) -> Media:
    await run.note(words=words)
    async with run.tools.sessions() as db, db.begin():
        media = await save_generated_media(
            db,
            run.tools.storage,
            workspace_id=run.job.workspace_id,
            content=sound.content,
            kind=MediaKind.AUDIO,
            mime=sound.mime,
            original_name=f"Voix - {run.input['title']}",
        )
        row = await db.get(ShotGeneration, row_id)
        if row is not None:
            row.voice_media_id = media.id
    return media


async def _ask(tts: TTSProvider, text: str, voice: str) -> ProviderJob:
    """Demande la voix ; refusée parce qu'une autre est en cours, elle est redemandée un peu après.
    Une demande restée sans réponse ne l'est pas : elle a peut-être été payée."""
    for wait_s in VOICE_WAITS_S:
        try:
            return await tts.generate(text, voice)
        except ProviderTimeout:
            raise
        except ProviderError as exc:
            if not exc.retryable:
                raise
        # Un peu de hasard : deux plans refusés ensemble ne reviennent pas ensemble.
        await asyncio.sleep(wait_s * random.uniform(0.7, 1.3))
    return await tts.generate(text, voice)


async def _say(run: JobRun, said: dict[str, str]) -> tuple[Download, float, list[Word]]:
    """Le texte dit par cette voix, sa durée en secondes et ses mots horodatés."""
    async with run.tools.sessions() as db:
        speaker = await db.get_one(Voice, uuid.UUID(said["id"]))
    tts = get_tts(run.tools.settings)
    job = await _ask(tts, said["text"], speaker.provider_voice_id)
    if not job.is_done:
        job = await wait(tts, job, timeout_s=120, every_s=1)
    await run.add_cost(job.real_cost)
    if job.error or not job.output_urls:
        raise job.error or ProviderFailed(detail="aucun son produit")
    sound = await tts.download(job.output_urls[0], MediaKind.AUDIO)
    try:
        metadata = await asyncio.to_thread(av_metadata, io.BytesIO(sound.content), MediaKind.AUDIO)
    except UnreadableMediaError as exc:
        raise ProviderFailed(detail="son illisible") from exc
    words = [
        Word(text=w.text, start_ms=round(w.start_s * 1000), end_ms=round(w.end_s * 1000))
        for w in job.words
    ]
    return sound, (metadata.duration_ms or 0) / 1000, words


# ── Vidéo ───────────────────────────────────────────────────────────────────


async def finish(
    run: JobRun, db: AsyncSession, provider: JobProvider, result: ProviderJob
) -> Output:
    """Range la vidéo et la retient pour le plan. Plan supprimé entre-temps : elle reste dans la
    bibliothèque."""
    [video, *_] = await save_outputs(
        db,
        run.tools.storage,
        provider,
        result,
        workspace_id=run.job.workspace_id,
        kind=MediaKind.VIDEO,
    )
    row = await _row(db, run)
    if row is not None:
        row.video_media_id = video.id
        await keep(db, row)
    return {"media_ids": [str(video.id)], "words": words_of(run.input, run.job.output)}


register(
    VIDEO_JOB,
    JobHandler(
        "Vidéo du plan",
        shoot,
        finish=finish,
        timeout_s=TIMEOUT_S,
        per_project=MAX_PARALLEL,
        changed=job_changed,
    ),
)
