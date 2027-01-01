"""Charge les musiques de NEEM et leurs fichiers (app/modules/music/data/).

Relançable sans doublon. Depuis backend/ :
    uv run python scripts/seed_music.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.core.db import SessionLocal, engine, import_all_models
from app.modules.media.storage import build_storage
from app.modules.music.seed import seed_music


async def main() -> None:
    import_all_models()
    try:
        async with SessionLocal() as session, session.begin():
            created, sent = await seed_music(session, build_storage(get_settings()))
        print(f"Musiques : {created} créée(s), {sent} fichier(s) envoyé(s)")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
