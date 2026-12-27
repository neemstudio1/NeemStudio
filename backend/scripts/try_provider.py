"""Essaie un modèle d'IA du catalogue, de la demande au fichier enregistré.

Depuis backend/ :
    # Factice (par défaut) : sans réseau ni base ; le fichier est écrit dans le dossier courant
    uv run python scripts/try_provider.py --model "flux schnell" --prompt "Un marché"

    # Réel : PAYANT, et le modèle doit être relié à un agrégateur (provider_ref).
    # L'image vient de la table media, le résultat y est enregistré (même espace)
    uv run python scripts/try_provider.py --mode real --model "flux 3 klein" \\
        --prompt "Même produit, fond blanc" --image <media_id>

--model : début de « nom usage qualité » (« flux schnell », « nano banana image_edit ») ou uuid.
En mode réel sans --image, un modèle d'images demande --workspace <uuid>.
"""

import argparse
import asyncio
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal, engine
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.modules.ai_gateway.errors import ProviderError
from app.modules.ai_gateway.interfaces import (
    ImageProvider,
    JobProvider,
    MediaRef,
    ProviderJob,
    VideoProvider,
)
from app.modules.ai_gateway.service import build_provider, media_refs, save_outputs, wait
from app.modules.catalog.rules import ModelKind
from app.modules.catalog.seed import ModelEntry, load_catalog
from app.modules.media.models import Media
from app.modules.media.rules import FILE_TYPES, MediaKind, MediaStatus
from app.modules.media.storage import build_storage

# Usage d'un modèle → nature du fichier qu'il produit.
OUTPUT = {
    ModelKind.IMAGE: MediaKind.IMAGE,
    ModelKind.IMAGE_EDIT: MediaKind.IMAGE,
    ModelKind.VIDEO_REF: MediaKind.VIDEO,
}


def label(model: ModelEntry) -> str:
    return " ".join(filter(None, (model.name, model.kind.value, model.quality)))


def find_model(query: str) -> ModelEntry:
    models = [model for model in load_catalog().models if model.kind in OUTPUT]
    found = [
        model
        for model in models
        if str(model.id) == query or label(model).lower().startswith(query.lower())
    ]
    if len(found) != 1:
        names = ", ".join(label(model) for model in found or models)
        raise SystemExit(f"« {query} » : préciser le modèle parmi {names}")
    return found[0]


async def generate(
    provider: JobProvider, model: ModelEntry, args: argparse.Namespace, refs: list[MediaRef]
) -> ProviderJob:
    if isinstance(provider, VideoProvider):
        if not refs:
            raise SystemExit("--image est obligatoire pour un modèle vidéo")
        job = await provider.generate(
            args.prompt,
            refs[0],
            duration_s=args.duration or (model.durations_s or [5])[0],
            ratio=args.ratio,
            resolution=args.resolution,
            audio=args.audio,
        )
    else:
        assert isinstance(provider, ImageProvider)
        job = await provider.generate(args.prompt, refs, ratio=args.ratio, seed=args.seed)
    print(f"Demande déposée : {job.endpoint} · {job.provider_job_id}")
    job = await wait(provider, job)
    if job.error:
        raise job.error
    cost = "inconnu" if job.real_cost is None else f"{job.real_cost} $"
    print(f"Terminé · coût réel : {cost}")
    return job


async def run_fake(provider: JobProvider, model: ModelEntry, args: argparse.Namespace) -> None:
    job = await generate(provider, model, args, [MediaRef("fake://image")])
    for number, url in enumerate(job.output_urls, start=1):
        file = await provider.download(url, OUTPUT[model.kind])
        path = Path(f"essai-{number}.{FILE_TYPES[file.mime or ''].extension}")
        await asyncio.to_thread(path.write_bytes, file.content)
        print(f"Fichier d'exemple : {path}")


async def run_real(
    provider: JobProvider, model: ModelEntry, args: argparse.Namespace, settings: Settings
) -> None:
    storage = build_storage(settings)
    try:
        refs: list[MediaRef] = []
        workspace_id, created_by = args.workspace, None
        if args.image:
            async with SessionLocal() as db:
                media = await db.get(Media, args.image)
            if media is None or media.kind != "image" or media.status != MediaStatus.READY:
                raise SystemExit("--image : aucune image prête avec cet identifiant")
            refs = await media_refs(storage, [media])
            workspace_id, created_by = media.workspace_id, media.created_by
        if workspace_id is None:
            raise SystemExit("Préciser --image ou --workspace")
        job = await generate(provider, model, args, refs)
        async with SessionLocal() as db, db.begin():
            medias = await save_outputs(
                db,
                storage,
                provider,
                job,
                workspace_id=workspace_id,
                kind=OUTPUT[model.kind],
                created_by=created_by,
            )
        urls = await storage.create_read_urls([m.storage_key for m in medias], expires_in=3600)
        for media in medias:
            print(f"Média {media.id} · {media.width} x {media.height}")
            print(f"  à voir pendant 1 h : {urls[media.storage_key]}")
    finally:
        await engine.dispose()


async def main(args: argparse.Namespace) -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL, json_logs=False)
    if args.mode:
        settings = settings.model_copy(update={"AI_PROVIDER_MODE": args.mode})
    model = find_model(args.model)
    try:
        provider = build_provider(model.kind, model.provider_ref, settings)
        print(f"{model.name} · mode {settings.AI_PROVIDER_MODE}")
        if settings.AI_PROVIDER_MODE == "fake":
            await run_fake(provider, model, args)
        else:
            await run_real(provider, model, args, settings)
    except AppError as exc:
        detail = f" ({exc.detail})" if isinstance(exc, ProviderError) and exc.detail else ""
        raise SystemExit(f"Échec : {exc.message}{detail}") from None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--model", required=True)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--image", type=uuid.UUID, help="id d'un média image")
    parser.add_argument("--workspace", type=uuid.UUID)
    parser.add_argument("--mode", choices=["fake", "real"], help="défaut : AI_PROVIDER_MODE")
    parser.add_argument("--ratio", default="9:16")
    parser.add_argument("--duration", type=int, help="secondes (défaut : la plus courte)")
    parser.add_argument("--resolution")
    parser.add_argument("--audio", action="store_true")
    parser.add_argument("--seed", type=int)
    return parser.parse_args()


if __name__ == "__main__":
    asyncio.run(main(parse_args()))
