"""Charge le catalogue (Studios, modèles, formats) depuis app/modules/catalog/data/*.yaml.

Relançable sans doublon. Depuis backend/ :
    uv run python scripts/seed_catalog.py               # base + visuels dans le bucket public
    uv run python scripts/seed_catalog.py --sans-images # base seulement
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.core.db import SessionLocal, engine
from app.modules.catalog.seed import load_catalog, seed_catalog, upload_images
from app.modules.media.storage import build_storage


async def main(with_images: bool) -> None:
    catalog = load_catalog()
    try:
        async with SessionLocal() as session, session.begin():
            report = await seed_catalog(session, catalog)
        print(f"Studios : {report.studios}")
        print(f"Modèles : {report.models}")
        print(f"Formats : {report.formats}")
        if with_images:
            count = await upload_images(build_storage(get_settings()))
            print(f"Visuels : {count} envoyé(s) dans le bucket public")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--sans-images", action="store_true", help="ne pas envoyer les visuels au stockage"
    )
    asyncio.run(main(with_images=not parser.parse_args().sans_images))
