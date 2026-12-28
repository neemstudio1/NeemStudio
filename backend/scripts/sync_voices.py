"""Remplit la bibliothèque de voix (table voices) depuis ElevenLabs. Lecture gratuite.

Relançable sans doublon, à refaire de temps en temps : les nouvelles voix arrivent, celles qui ont
disparu ne sont plus proposées. Compter une dizaine de minutes. Depuis backend/, avec
AI_KEYS__ELEVENLABS dans .env :
    uv run python scripts/sync_voices.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.core.db import SessionLocal, engine, import_all_models
from app.modules.voices.rules import PROVIDER
from app.modules.voices.sync import ElevenLabs, sync_voices


async def main() -> int:
    import_all_models()
    key = get_settings().AI_KEYS.get(PROVIDER)
    if key is None:
        print("AI_KEYS__ELEVENLABS manque dans .env")
        return 1
    try:
        async with ElevenLabs(key.get_secret_value()) as source:
            report = await sync_voices(
                SessionLocal, source, lambda n, total: print(f"  {n} / {total}", flush=True)
            )
    finally:
        await engine.dispose()
    print(f"Voix : {report.received} reçues, {report.kept} proposées")
    if not report.complete:
        print("Liste incomplète : aucune voix désactivée. Relancez plus tard.")
        return 1
    print(f"{report.deactivated} voix ne sont plus proposées")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
