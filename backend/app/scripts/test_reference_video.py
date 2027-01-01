"""Essaie un modèle vidéo sur un plan d'un vrai projet : fiches, voix et prompt en une demande.

Depuis backend/ :
    # Montre seulement ce qui partirait : rien n'est envoyé, rien n'est payé
    uv run python -m app.scripts.test_reference_video --project <id> --model "minimax h3 max"

    # PAYANT : enregistre la voix (ElevenLabs), puis fait la vidéo (fal.ai)
    uv run python -m app.scripts.test_reference_video --project <id> --model "minimax h3 max" \\
        --lancer

--plan : numéro du plan (1 par défaut). --audio voix.mp3 : cette voix au lieu d'en enregistrer une.
--model : début du nom ; le modèle doit exister dans la qualité du projet.
Rien n'est écrit en base et aucun crédit n'est débité : le lien affiché vient du fournisseur, qui
ne garde la vidéo que quelques jours.
"""

import argparse
import asyncio
import io
import sys
import uuid
from pathlib import Path

from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal, engine
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.modules.ai_gateway.errors import ProviderError
from app.modules.ai_gateway.interfaces import Download, MediaRef, ProviderJob
from app.modules.ai_gateway.service import get_tts, media_refs, spec_of, video_provider_of, wait
from app.modules.catalog.models import AiModel
from app.modules.catalog.rules import ModelKind
from app.modules.catalog.seed import load_catalog
from app.modules.generation import service as generation
from app.modules.generation.rules import TIMEOUT_S, VOICE_MIN_S, speed_for
from app.modules.media.models import Media
from app.modules.media.probe import av_metadata
from app.modules.media.rules import MediaKind
from app.modules.media.sound import lengthened, quickened, trimmed
from app.modules.media.storage import StorageBackend, build_storage
from app.modules.projects.models import Project
from app.modules.voices.models import Voice


def _done(job: ProviderJob, what: str) -> str:
    if job.error:
        raise job.error
    cost = "inconnu" if job.real_cost is None else f"{job.real_cost} $"
    print(f"{what} · coût réel : {cost}")
    return job.output_urls[0]


async def _record(settings: Settings, speaker: Voice, text: str) -> Download:
    tts = get_tts(settings)
    url = _done(await wait(tts, await tts.generate(text, speaker.provider_voice_id)), "Voix")
    return await tts.download(url, MediaKind.AUDIO)


async def _hosted(storage: StorageBackend, sound: bytes, key: str, room_s: float) -> MediaRef:
    """Dépose la voix, à la bonne durée, à une adresse que le fournisseur peut lire."""
    seconds = (av_metadata(io.BytesIO(sound), MediaKind.AUDIO).duration_ms or 0) / 1000
    if speed_for(seconds, room_s) != 1:
        sound, seconds, _ = trimmed(sound)
        speed = speed_for(seconds, room_s)
        if speed is None:
            raise SystemExit(f"Voix trop longue ({seconds:.1f} s) : rien n’a été envoyé à fal.ai.")
        sound, seconds = quickened(sound, speed), seconds / speed
    if seconds < VOICE_MIN_S:
        sound = lengthened(sound, VOICE_MIN_S)
        seconds = VOICE_MIN_S
    mime = "audio/wav" if sound[:4] == b"RIFF" else "audio/mpeg"
    await storage.write(key, sound, content_type=mime)
    return MediaRef((await storage.create_read_urls([key], expires_in=3600))[key], seconds)


async def main(args: argparse.Namespace) -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL, json_logs=False)
    storage = build_storage(settings)
    async with SessionLocal() as db:
        project = await db.get(Project, args.project)
        if project is None:
            raise SystemExit("Aucun projet avec cet identifiant.")
        studio = await generation.read(db, project)
        if not 1 <= args.plan <= len(studio.takes):
            raise SystemExit(f"Ce projet a {len(studio.takes)} plan(s).")
        take = studio.takes[args.plan - 1]
        models = list(
            await db.scalars(
                select(AiModel).where(
                    AiModel.kind == ModelKind.VIDEO_REF,
                    AiModel.quality == studio.board.quality,
                    AiModel.is_active,
                )
            )
        )
        found = [m for m in models if m.name.lower() == args.model.lower()] or [
            m for m in models if m.name.lower().startswith(args.model.lower())
        ]
        if not models:
            quality = studio.board.quality.value
            raise SystemExit(f"Aucun modèle en {quality} : changer la qualité au Storyboard.")
        if len(found) != 1:
            names = ", ".join(sorted(m.name for m in found or models))
            raise SystemExit(f"En {studio.board.quality.value}, préciser le modèle parmi {names}")
        model = found[0]
        order = generation.order_of(studio, take, model)
        ids = [uuid.UUID(i) for i in order["reference_ids"]]
        medias = {m.id: m for m in await db.scalars(select(Media).where(Media.id.in_(ids)))}
        said = order["voice"]
        speaker = await db.get(Voice, uuid.UUID(said["id"])) if said else None

    print(f"{model.name} · {order['quality']} · {order['ratio']} · {order['duration_s']} s")
    print(f"\n{order['prompt']}\n\nFiches jointes :")
    for number, ref in enumerate(take.references, start=1):
        print(f"  {number}. {ref.kind.value} · {ref.label} · média {ref.media_id}")
    joined = bool(said and said["on_screen"])
    if not said:
        print("Voix : aucune")
    else:
        where = "jointe à la vidéo" if joined else "voix off, posée au montage"
        print(f"Voix : {speaker.name if speaker else '?'} · « {said['text']} » ({where})")
    cost = next((m.provider_cost_usd for m in load_catalog().models if m.id == model.id), None)
    estimate = (cost or 0) * order["duration_s"]
    print(f"Coût estimé de la vidéo : {estimate} $")
    if not args.lancer:
        print("\nRien n’a été envoyé. Ajouter --lancer pour faire la vidéo (payant).")
        return

    provider = video_provider_of(model, settings)
    voice, key = None, f"essais/{uuid.uuid4()}"
    try:
        if joined and speaker is not None:
            sound = (
                await asyncio.to_thread(args.audio.read_bytes)
                if args.audio
                else (await _record(settings, speaker, said["text"])).content
            )
            longest = spec_of(model.provider_ref).voice.max_s
            room = min(order["duration_s"], longest or order["duration_s"])
            voice = await _hosted(storage, sound, key, room)
            print(f"Durée de la voix : {voice.seconds:.1f} s")
        job = await provider.generate(
            order["prompt"],
            await media_refs(storage, [medias[i] for i in ids]),
            voice,
            duration_s=order["duration_s"],
            ratio=order["ratio"],
            resolution=order["quality"],
        )
        print(f"Demande déposée : {job.provider_job_id}")
        print(f"À voir : {_done(await wait(provider, job, timeout_s=TIMEOUT_S), 'Vidéo')}")
    finally:
        if voice is not None:
            await storage.delete([key])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--project", type=uuid.UUID, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--plan", type=int, default=1)
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--lancer", action="store_true", help="envoie vraiment la demande (payant)")
    return parser.parse_args()


async def _run(args: argparse.Namespace) -> None:
    try:
        await main(args)
    except AppError as exc:
        detail = f" ({exc.detail})" if isinstance(exc, ProviderError) and exc.detail else ""
        raise SystemExit(f"Échec : {exc.message}{detail}") from None
    finally:
        await engine.dispose()


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    asyncio.run(_run(parse_args()))
