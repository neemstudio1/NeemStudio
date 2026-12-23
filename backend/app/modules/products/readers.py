"""Lecture d'une page produit : Shopify si la boutique répond en JSON, sinon Firecrawl."""

import asyncio
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

import httpx
import structlog

from app.core.config import Settings
from app.modules.products import browser
from app.modules.products import shopify_repository as shopify
from app.modules.products.fetch import ReadFailedError, Resolver, fetch
from app.modules.products.html import clean_lines, page_currency, page_text
from app.modules.products.rules import (
    MAX_FOUND_IMAGES,
    PAGE_TEXT_MAX,
    ExtractionMethod,
    FailureReason,
)

logger = structlog.get_logger("app.products")

FIRECRAWL_URL = "https://api.firecrawl.dev/v2/scrape"
FIRECRAWL_TIMEOUT_S = 60.0
FIRECRAWL_RETRY_AFTER_S = 2.0
# En dessous, la page n'a pas de vraie description.
MIN_TEXT = 200
# Pages de vérification anti-robot ou d'accès refusé, servies avec un statut 200.
_BLOCKED = re.compile(
    r"captcha|verify you are (a )?human|just a moment\.\.\.|attention required|access denied"
    r"|enable javascript and cookies|vérifiez que vous (êtes|n'êtes pas)",
    re.IGNORECASE,
)
_MD_IMAGE = re.compile(r"!\[[^\]]*\]\((https://[^)\s]+)")


@dataclass(frozen=True, slots=True)
class PageContent:
    text: str
    title: str | None
    image_urls: list[str]
    method: ExtractionMethod
    duration_ms: int
    # Shopify : réponse brute et données sûres, prioritaires sur le texte.
    raw_payload: dict[str, Any] | None = None
    shopify: dict[str, Any] = field(default_factory=dict)
    # Ce que la lecture nous a coûté, en dollars.
    cost_usd: Decimal = Decimal(0)


class PageReader(Protocol):
    async def read(self, url: str) -> PageContent: ...


def finish_text(text: str) -> str:
    """Contrôles communs : page d'erreur, captcha, page vide ; texte limité."""
    text = clean_lines(text)
    if _BLOCKED.search(text[:3000]) and len(text) < 3000:
        raise ReadFailedError(FailureReason.BLOCKED, "captcha ou accès refusé")
    if len(text) < MIN_TEXT:
        raise ReadFailedError(FailureReason.EMPTY, f"{len(text)} caractères")
    return text[:PAGE_TEXT_MAX]


def _unique(urls: list[str]) -> list[str]:
    return list(dict.fromkeys(url for url in urls if url.startswith("https://")))[:MAX_FOUND_IMAGES]


class ShopifyReader:
    """Deux sources : le JSON (titre, marque, prix, images, description) et le HTML de la page
    (bénéfices, FAQ, avis)."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        found: shopify.Fetched,
        resolver: Resolver | None = None,
        *,
        html: str | None = None,
    ) -> None:
        self.client, self.found, self.resolver = client, found, resolver
        # Page déjà lue (par le navigateur) : on ne la redemande pas.
        self.html = html

    async def read(self, url: str) -> PageContent:
        start = time.perf_counter()
        product = self.found.product
        html = self.html or ""
        if self.html is None:
            try:
                page = await fetch(self.client, url, accept="text/html", resolver=self.resolver)
                if page.status == 200:
                    html = page.content.decode("utf-8", errors="replace")
            except ReadFailedError as exc:  # le JSON suffit pour remplir la fiche
                logger.info("shopify_page_unread", reason=exc.reason.value)
        price, compare_at = shopify.prices(product)
        facts = {
            "id": product.id,
            "title": product.title,
            "vendor": product.vendor,
            "product_type": product.product_type,
            "tags": product.tags,
            "price": str(price) if price is not None else None,
            "compare_at_price": str(compare_at) if compare_at is not None else None,
            # D'abord celle des variantes, sinon celle annoncée par la page.
            "currency": shopify.currency(product) or (page_currency(html) if html else None),
            "options": shopify.summarize_options_for_llm(product),
            "description": shopify.clean_body_html(product.body_html) or None,
        }
        body = page_text(html) if html else ""
        description = shopify.clean_body_html(product.body_html)
        text = "\n".join(part for part in (description, body) if part)
        return PageContent(
            # Le JSON suffit : une fiche Shopify n'est jamais « vide ».
            text=clean_lines(text)[:PAGE_TEXT_MAX] or product.title,
            title=product.title,
            image_urls=_unique(shopify.image_urls(product)),
            method=ExtractionMethod.SHOPIFY,
            duration_ms=int((time.perf_counter() - start) * 1000),
            raw_payload=self.found.raw,
            shopify=facts,
        )


class FirecrawlReader:
    """Tout autre site. Une page lue = 1 crédit Firecrawl."""

    def __init__(self, client: httpx.AsyncClient, key: str, credit_usd: Decimal) -> None:
        self.client, self.key, self.credit_usd = client, key, credit_usd

    async def read(self, url: str) -> PageContent:
        start = time.perf_counter()
        body = {
            "url": url,
            "formats": ["markdown", "images"],
            "onlyMainContent": True,
            "timeout": int((FIRECRAWL_TIMEOUT_S - 5) * 1000),
        }
        answer = await self._post(body)
        data = answer.get("data") or {}
        metadata = data.get("metadata") or {}
        status = int(metadata.get("statusCode") or 200)
        if status in (401, 403, 429, 503):
            raise ReadFailedError(FailureReason.BLOCKED, f"page en {status}")
        if status >= 400:
            raise ReadFailedError(FailureReason.EMPTY, f"page en {status}")
        markdown = str(data.get("markdown") or "")
        images = [str(u) for u in data.get("images") or []] + _MD_IMAGE.findall(markdown)
        if og := metadata.get("ogImage"):
            images.insert(0, str(og))
        return PageContent(
            text=finish_text(_MD_IMAGE.sub("", markdown)),
            title=metadata.get("title") or metadata.get("ogTitle"),
            image_urls=_unique(images),
            method=ExtractionMethod.FIRECRAWL,
            duration_ms=int((time.perf_counter() - start) * 1000),
            cost_usd=self.credit_usd,
        )

    async def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        """Une seule relance, sur une erreur temporaire."""
        for attempt in (1, 2):
            try:
                response = await self.client.post(
                    FIRECRAWL_URL,
                    json=body,
                    headers={"Authorization": f"Bearer {self.key}"},
                    timeout=FIRECRAWL_TIMEOUT_S,
                )
            except httpx.TimeoutException as exc:
                if attempt == 2:
                    raise ReadFailedError(FailureReason.TIMEOUT, "firecrawl sans réponse") from exc
            except httpx.HTTPError as exc:
                if attempt == 2:
                    raise ReadFailedError(FailureReason.BLOCKED, type(exc).__name__) from exc
            else:
                status = response.status_code
                if status == 200:
                    answer: dict[str, Any] = response.json()
                    if answer.get("success") is False:
                        raise ReadFailedError(FailureReason.BLOCKED, str(answer.get("error"))[:200])
                    return answer
                if status == 402:
                    raise ReadFailedError(FailureReason.QUOTA_EXCEEDED, "crédits Firecrawl épuisés")
                if status not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                    reason = {
                        408: FailureReason.TIMEOUT,
                        429: FailureReason.QUOTA_EXCEEDED,
                    }.get(status, FailureReason.BLOCKED)
                    raise ReadFailedError(reason, f"firecrawl {status}")
            await asyncio.sleep(FIRECRAWL_RETRY_AFTER_S)
        raise AssertionError("inatteignable")


SAMPLE_PAGE = """Sérum Éclat Karité — Lumi Skin
Sérum visage au beurre de karité et à la niacinamide. Flacon compte-gouttes de 30 ml.
Pour peaux mixtes à sèches. Teint plus lumineux, routine simplifiée en un seul geste.
Ingrédients : beurre de karité, niacinamide, glycérine, huile de jojoba.
Prix : 12 500 FCFA. Livraison en 24 h à Abidjan, paiement à la livraison.
Réduit les taches en 14 jours.
Avis : « Ma peau est plus douce dès la première semaine » — Awa, Abidjan.
FAQ : Le sérum laisse-t-il un film gras ? Non, la texture pénètre rapidement.
"""


class FakeReader:
    """Mode factice sans clé Firecrawl : une page d'exemple, sans réseau ni dépense."""

    async def read(self, url: str) -> PageContent:
        return PageContent(
            text=SAMPLE_PAGE,
            title="Sérum Éclat Karité",
            image_urls=[],
            method=ExtractionMethod.FIRECRAWL,
            duration_ms=0,
        )


async def read_page(
    url: str,
    settings: Settings,
    client: httpx.AsyncClient,
    resolver: Resolver | None = None,
) -> PageContent:
    """Shopify d'abord (gratuit) ; boutique qui refuse les programmes : un vrai navigateur ;
    sinon Firecrawl. robots.txt qui interdit la lecture : échec « blocked »."""
    attempt = await shopify.fetch_product(client, url, resolver)
    if attempt.found is not None:
        return await ShopifyReader(client, attempt.found, resolver).read(url)
    if attempt.blocked and settings.BROWSER_FALLBACK:
        page = await browser.read_shopify(url, settings)
        found = shopify.parse(page.raw) if page else None
        if page and found:
            logger.info("shopify_read_by_browser", duration_ms=page.duration_ms)
            return await ShopifyReader(client, found, resolver, html=page.html).read(url)
    key = settings.FIRECRAWL_API_KEY.get_secret_value() if settings.FIRECRAWL_API_KEY else ""
    if key:
        return await FirecrawlReader(client, key, settings.FIRECRAWL_CREDIT_USD).read(url)
    if settings.AI_PROVIDER_MODE == "fake":
        return await FakeReader().read(url)
    logger.warning("firecrawl_key_missing")
    raise ReadFailedError(FailureReason.BLOCKED, "FIRECRAWL_API_KEY manquante")
