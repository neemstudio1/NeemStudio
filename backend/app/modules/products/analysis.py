"""Remplissage de la fiche par l'IA : un seul appel, au schéma ProductAnalysis."""

import json
import re
import uuid
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from app.modules.ai_gateway.interfaces import LLMMessage, LLMProvider, LLMResult
from app.modules.products.models import Product
from app.modules.products.readers import PageContent
from app.modules.products.rules import (
    LISTS,
    MAX_FOUND_IMAGES,
    MAX_ITEMS,
    ExtractionMethod,
    ItemSource,
    ItemStatus,
    PriceStatus,
    to_minor,
)

PROMPT_FILE = Path(__file__).parent / "prompts" / "product_analysis.md"
ITEM_MAX = 300


# ── Schéma demandé à l'IA ───────────────────────────────────────────────────


class AnalysisPrice(BaseModel):
    amount: float | None
    currency: str | None
    status: Literal["to_confirm"]


class AnalysisClaim(BaseModel):
    text: str
    status: Literal["verified", "to_confirm", "excluded"]
    reason: str | None


class ProductAnalysis(BaseModel):
    name: str
    brand: str | None
    price: AnalysisPrice
    promise: list[str]
    ingredients: list[str]
    benefits: list[str]
    claims: list[AnalysisClaim]
    objections: list[str]
    reviews_summary: str | None
    target_audience: str | None
    category: str | None


@cache
def prompt() -> tuple[str, str]:
    """Texte du prompt et sa version (première ligne du fichier)."""
    text = PROMPT_FILE.read_text(encoding="utf-8")
    found = re.search(r"version:\s*(\w+)", text.splitlines()[0])
    return text, found.group(1) if found else "?"


def messages(page: PageContent) -> list[LLMMessage]:
    parts = []
    if page.shopify:
        facts = {k: v for k, v in page.shopify.items() if v not in (None, "")}
        parts.append(f"<shopify>\n{json.dumps(facts, ensure_ascii=False, indent=1)}\n</shopify>")
    # Les balises ne peuvent pas être refermées depuis le texte de la page.
    text = page.text.replace("</page>", "")
    parts.append(f"<page>\nTitre : {page.title or ''}\n{text}\n</page>")
    return [
        LLMMessage("system", prompt()[0]),
        LLMMessage("user", "\n\n".join(parts) + "\n\nRemplis la fiche de ce produit."),
    ]


async def analyze(llm: LLMProvider, page: PageContent) -> LLMResult[ProductAnalysis]:
    return await llm.complete(messages(page), ProductAnalysis, temperature=0)


# ── Garde-fou : ce que l'IA aurait laissé passer ────────────────────────────

# Chiffré, médical ou garanti : jamais dans un script, même si l'IA l'a jugé acceptable.
_RISKY = re.compile(
    r"\b\d+[\d,.]*\s*(%|jours?|nuits?|semaines?|mois|heures?|kg|kilos?|"
    r"days?|nights?|weeks?|hours?)(?!\w)"
    r"|dès (la|le) premi[eè]re?|garanti|définitivement|guéri|soign|\btrait(e|ement)\b"
    r"|(very |the )?first (night|day|use|week)|overnight|première (nuit|utilisation|semaine)"
    r"|miracle|instantané|immédiat|\b(cures?|heals?|guarantee[sd]?)\b",
    re.IGNORECASE,
)
# Listes où le garde-fou s'applique : ce que le produit promet. Pas les ingrédients
# (« 100 % coton »), ni les objections ou les avis.
GUARDED = ("promise", "benefits", "claims")
RISKY_REASON = "Promesse chiffrée, médicale ou de résultat garanti : à ne pas utiliser."


def item(
    text: str,
    status: ItemStatus = ItemStatus.VERIFIED,
    reason: str | None = None,
    source: ItemSource = ItemSource.ANALYSIS,
) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "text": text.strip()[:ITEM_MAX],
        "status": status.value,
        "reason": reason[:ITEM_MAX] if reason else None,
        "source": source.value,
    }


def guarded(text: str, status: ItemStatus, reason: str | None) -> dict[str, Any]:
    if status is not ItemStatus.EXCLUDED and _RISKY.search(text):
        return item(text, ItemStatus.EXCLUDED, RISKY_REASON)
    return item(text, status, reason)


def lists_of(result: ProductAnalysis) -> dict[str, list[dict[str, Any]]]:
    def plain(values: list[str], *, guard: bool = True) -> list[dict[str, Any]]:
        unique = list(dict.fromkeys(v.strip() for v in values if v.strip()))[:MAX_ITEMS]
        if not guard:
            return [item(v) for v in unique]
        return [guarded(v, ItemStatus.VERIFIED, None) for v in unique]

    claims = [
        guarded(c.text, ItemStatus(c.status), c.reason) for c in result.claims if c.text.strip()
    ]
    reviews = [result.reviews_summary] if result.reviews_summary else []
    lists = {
        "promise": plain(result.promise),
        "ingredients": plain(result.ingredients, guard=False),
        "benefits": plain(result.benefits),
        "claims": claims[:MAX_ITEMS],
        "objections": plain(result.objections, guard=False),
        "reviews": plain(reviews, guard=False),
    }
    assert set(lists) == set(LISTS)
    return lists


def _first(*values: Any, limit: int) -> str | None:
    """Première valeur non vide, coupée à `limit` caractères."""
    for value in values:
        if value is not None and str(value).strip():
            return str(value).strip()[:limit]
    return None


def apply(product: Product, page: PageContent, result: ProductAnalysis) -> None:
    """La fiche reprend l'analyse ; pour Shopify, titre, marque, prix et devise viennent du JSON."""
    facts = page.shopify
    product.name = _first(facts.get("title"), result.name, product.name, limit=120) or "Produit"
    product.brand_name = _first(facts.get("vendor"), result.brand, limit=120)
    product.category = _first(result.category, facts.get("product_type"), limit=60)
    product.audience = _first(result.target_audience, limit=300)
    product.description = _first(facts.get("description"), product.description, limit=20_000)

    currency = (_first(facts.get("currency"), result.price.currency, limit=3) or "").upper()
    amount: Any = facts.get("price") if page.method is ExtractionMethod.SHOPIFY else None
    if amount is None:
        amount = result.price.amount
    minor = to_minor(amount, currency) if amount is not None and len(currency) == 3 else None
    product.price_amount = minor
    product.price_currency = currency if minor is not None else None
    # Toujours à confirmer après une analyse, même si l'utilisateur l'avait confirmé.
    product.price_status = PriceStatus.TO_CONFIRM

    product.analysis = lists_of(result)
    product.found_images = page.image_urls[:MAX_FOUND_IMAGES]
