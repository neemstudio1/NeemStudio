"""Recours au navigateur : lire une boutique Shopify qui refuse les programmes (403, 429).

Ces boutiques (Cloudflare, protection Shopify) demandent d'exécuter une vérification en
JavaScript. Un vrai Chromium sans fenêtre ouvre la page produit, passe la vérification comme un
visiteur, puis lit le JSON du produit depuis la page.

Protections :
- toute requête du navigateur vers une machine non publique est refusée (comme fetch.py) ;
- images, polices, styles et médias ne sont pas chargés (plus rapide, rien d'utile pour nous) ;
- BROWSER_CONCURRENCY navigateurs au plus en même temps par worker (~300 Mo chacun).
"""

import asyncio
import json
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import structlog

from app.core.config import Settings
from app.modules.products.fetch import HEADERS, ReadFailedError, ensure_public

logger = structlog.get_logger("app.products")

PAGE_TIMEOUT_MS = 25_000
SLOT_WAIT_S = 30.0
_SKIPPED = {"image", "font", "stylesheet", "media", "texttrack", "eventsource", "websocket"}

_slots: threading.BoundedSemaphore | None = None
_slots_lock = threading.Lock()


def _semaphore(size: int) -> threading.BoundedSemaphore:
    """Un compteur par processus : le worker relance une boucle asyncio à chaque tâche."""
    global _slots
    with _slots_lock:
        if _slots is None:
            _slots = threading.BoundedSemaphore(size)
        return _slots


@dataclass(frozen=True, slots=True)
class BrowserPage:
    raw: dict[str, Any]  # réponse JSON du produit
    html: str  # page produit, après la vérification
    duration_ms: int


class _PublicOnly:
    """Refuse les requêtes du navigateur vers notre réseau interne. Un nom déjà vérifié ne
    l'est pas deux fois."""

    def __init__(self) -> None:
        self.checked: dict[str, bool] = {}

    async def allows(self, url: str) -> bool:
        parts = urlsplit(url)
        if parts.scheme in ("data", "blob"):
            return True
        host = parts.hostname or ""
        if host not in self.checked:
            try:
                await ensure_public(f"https://{host}/")
                self.checked[host] = parts.scheme in ("https", "http")
            except ReadFailedError:
                self.checked[host] = False
        return self.checked[host]


async def read_shopify(url: str, settings: Settings) -> BrowserPage | None:
    """Le JSON Shopify et le HTML de la page, lus par un vrai navigateur. None en cas d'échec
    (noté dans les journaux) : l'appelant passe alors à Firecrawl."""
    slots = _semaphore(settings.BROWSER_CONCURRENCY)
    if not await asyncio.to_thread(slots.acquire, True, SLOT_WAIT_S):
        logger.warning("browser_busy")
        return None
    try:
        return await _read(url)
    except Exception as exc:
        logger.warning("browser_failed", error=type(exc).__name__, detail=str(exc)[:200])
        return None
    finally:
        slots.release()


async def _read(url: str) -> BrowserPage | None:
    from playwright.async_api import Route, async_playwright

    start = time.perf_counter()
    guard = _PublicOnly()

    async def screen(route: Route) -> None:
        request = route.request
        if request.resource_type in _SKIPPED or not await guard.allows(request.url):
            await route.abort()
        else:
            await route.continue_()

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            context = await browser.new_context(
                user_agent=HEADERS["User-Agent"], locale="fr-FR", service_workers="block"
            )
            await context.route("**/*", screen)
            page = await context.new_page()
            response = await page.goto(url, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)
            # Une redirection vers un autre site : on ne lit pas son JSON.
            if response is None or urlsplit(page.url).hostname != urlsplit(url).hostname:
                logger.info("browser_redirected", status=response.status if response else None)
                return None
            answer = await page.evaluate(
                """async (target) => {
                    const r = await fetch(target, {headers: {Accept: 'application/json'}});
                    return {status: r.status, body: r.ok ? await r.text() : null};
                }""",
                f"{url}.json",
            )
            if answer.get("status") != 200 or not answer.get("body"):
                logger.info("browser_json_refused", status=answer.get("status"))
                return None
            raw = json.loads(answer["body"])
            html = await page.content()
        finally:
            await browser.close()
    if not isinstance(raw, dict):
        return None
    return BrowserPage(raw=raw, html=html, duration_ms=int((time.perf_counter() - start) * 1000))
