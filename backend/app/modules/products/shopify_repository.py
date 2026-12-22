"""Boutiques Shopify : toute page produit Shopify répond aussi en JSON à {url}/.json.

C'est la réponse qui décide, pas le nom de domaine : beaucoup de boutiques Shopify ont le leur.
"""

import json
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.modules.products.fetch import ReadFailedError, Resolver, fetch
from app.modules.products.html import html_to_text

MAX_OPTION_VALUES = 8


async def fetch_product(
    client: httpx.AsyncClient, url: str, resolver: Resolver | None = None
) -> dict[str, Any] | None:
    """Le produit Shopify de cette page, ou None si ce n'est pas une page produit Shopify."""
    try:
        answer = await fetch(client, f"{url}/.json", accept="application/json", resolver=resolver)
    except ReadFailedError:
        return None
    if answer.status != 200:
        return None
    try:
        product = json.loads(answer.content).get("product")
    except (ValueError, AttributeError):
        return None
    if not isinstance(product, dict) or not product.get("title"):
        return None
    return product


def clean_body_html(body_html: str | None) -> str:
    """Description du produit en texte. Vide si Shopify n'en a pas (body_html: null)."""
    return html_to_text(body_html)


def _decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount >= 0 else None


def prices(product: dict[str, Any]) -> tuple[Decimal | None, Decimal | None]:
    """Prix le plus bas des variantes, et son prix barré s'il est plus élevé."""
    best: tuple[Decimal, Decimal | None] | None = None
    for variant in product.get("variants") or []:
        price = _decimal(variant.get("price"))
        if price is not None and (best is None or price < best[0]):
            best = (price, _decimal(variant.get("compare_at_price")))
    if best is None:
        return None, None
    price, compare_at = best
    return price, compare_at if compare_at is not None and compare_at > price else None


def image_urls(product: dict[str, Any]) -> list[str]:
    urls = [image.get("src") for image in product.get("images") or [] if isinstance(image, dict)]
    return [url for url in urls if isinstance(url, str) and url.startswith("https://")]


def summarize_options_for_llm(product: dict[str, Any]) -> str:
    """Options en quelques lignes, même avec des centaines de variantes."""
    lines = []
    for option in product.get("options") or []:
        values = [str(value) for value in option.get("values") or []]
        if not values or values == ["Default Title"]:
            continue
        shown = ", ".join(values[:MAX_OPTION_VALUES])
        more = len(values) - MAX_OPTION_VALUES
        lines.append(
            f"{option.get('name', 'Option')} : {shown}" + (f" (+{more})" if more > 0 else "")
        )
    variants = product.get("variants") or []
    amounts = [p for v in variants if (p := _decimal(v.get("price"))) is not None]
    if len(variants) > 1:
        line = f"{len(variants)} variantes"
        if amounts and min(amounts) != max(amounts):
            line += f", prix de {min(amounts)} à {max(amounts)}"
        lines.append(line)
    return "\n".join(lines)
