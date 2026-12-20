"""Job de démonstration : attend en faisant avancer la barre. Essaie tout le mécanisme sans IA."""

import asyncio

from app.modules.ai_gateway.errors import ProviderInvalidInput, ProviderRateLimited
from app.modules.jobs.registry import JobHandler, Output, register
from app.modules.jobs.runner import JobRun

DEMO = "demo.sleep"
DEMO_FFMPEG = "demo.ffmpeg"


async def sleep(run: JobRun) -> Output:
    """input : seconds, et fail (« rate_limited » ou « invalid_input ») pour simuler un échec."""
    seconds = float(run.input.get("seconds", 5))
    steps = max(int(seconds * 2), 1)
    for step in range(steps):
        await run.report_progress(step * 100 // steps, f"Étape {step + 1} sur {steps}")
        await asyncio.sleep(seconds / steps)
    match run.input.get("fail"):
        case "rate_limited":
            raise ProviderRateLimited(detail="simulé")
        case "invalid_input":
            raise ProviderInvalidInput(detail="simulé")
    return {}


register(DEMO, JobHandler("Démonstration", sleep, timeout_s=120))
register(DEMO_FFMPEG, JobHandler("Démonstration de montage", sleep, timeout_s=120, ffmpeg=True))
