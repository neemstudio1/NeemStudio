"""Charge les 12 talents publics de NEEM et leurs images (app/modules/talents/data/).

Relançable sans doublon. Depuis backend/ :
    uv run python scripts/seed_talents.py               # base + images dans le stockage
    uv run python scripts/seed_talents.py --sans-images # base seulement (images déjà envoyées)
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.core.db import SessionLocal, engine, import_all_models
from app.modules.media.storage import build_storage
from app.modules.talents.seed import seed_talents


async def main(with_images: bool) -> None:
    import_all_models()  # les clés étrangères des talents visent workspaces, users, media
    storage = build_storage(get_settings()) if with_images else None
    try:
        async with SessionLocal() as session, session.begin():
            report = await seed_talents(session, storage)
        print(f"Talents : {report.created} créé(s), {report.updated} mis à jour")
        print(f"Images : {report.images} envoyée(s) ou mise(s) à jour")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--sans-images", action="store_true", help="ne pas envoyer les images au stockage"
    )
    asyncio.run(main(with_images=not parser.parse_args().sans_images))
