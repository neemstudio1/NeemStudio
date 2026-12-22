"""Boutiques Shopify : toute page produit Shopify répond aussi en JSON à {url}/.json.

C'est la réponse qui décide, pas le nom de domaine : beaucoup de boutiques Shopify ont le leur.
Les modèles ci-dessous suivent des réponses réelles, pas seulement la documentation : valeurs
null, prix en texte, compare_at_price vide (""), option fantôme « Title », tags en liste ou en
texte, devise sur chaque variante.
"""

import json
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

import httpx
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

from app.modules.products.fetch import ReadFailedError, Resolver, fetch
from app.modules.products.html import html_to_text

MAX_OPTION_VALUES = 8


def _text(value: Any) -> str:
    """null → "" ; liste (tags) → « a, b »."""
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value)


Text = Annotated[str, BeforeValidator(_text)]


class _Model(BaseModel):
    # Shopify ajoute des champs sans prévenir : on ne garde que ceux qu'on lit.
    model_config = ConfigDict(extra="ignore")


class ShopifyVariant(_Model):
    title: Text = ""
    # Toujours une chaîne (« 39.95 »), jamais un nombre.
    price: Text = ""
    # "" (pas null) quand la variante n'est pas en promotion.
    compare_at_price: Text = ""
    # Présente sur certaines boutiques seulement.
    price_currency: Text = ""
    option1: str | None = None
    option2: str | None = None
    option3: str | None = None


class ShopifyOption(_Model):
    name: Text = ""
    values: list[Text] = Field(default_factory=list)


class ShopifyImage(_Model):
    src: Text = ""
    alt: Text = ""


class ShopifyProduct(_Model):
    id: int | None = None
    title: Text
    body_html: Text = ""
    vendor: Text = ""
    product_type: Text = ""
    handle: Text = ""
    tags: Text = ""
    variants: list[ShopifyVariant] = Field(default_factory=list)
    options: list[ShopifyOption] = Field(default_factory=list)
    images: list[ShopifyImage] = Field(default_factory=list)
    image: ShopifyImage | None = None

    @property
    def real_options(self) -> list[ShopifyOption]:
        """Sans l'option fantôme « Title » / « Default Title » d'un produit sans déclinaison."""
        return [
            option
            for option in self.options
            if option.name.lower() != "title" and option.values not in ([], ["Default Title"])
        ]


class Fetched(BaseModel):
    product: ShopifyProduct
    # Réponse brute, gardée telle quelle (products.raw_payload).
    raw: dict[str, Any]


async def fetch_product(
    client: httpx.AsyncClient, url: str, resolver: Resolver | None = None
) -> Fetched | None:
    """Le produit Shopify de cette page, ou None si ce n'est pas une page produit Shopify."""
    try:
        answer = await fetch(client, f"{url}/.json", accept="application/json", resolver=resolver)
    except ReadFailedError:
        return None
    if answer.status != 200:
        return None
    try:
        raw = json.loads(answer.content)
        product = ShopifyProduct.model_validate(raw["product"])
    except (ValueError, KeyError, TypeError, ValidationError):
        return None
    if not product.title.strip():
        return None
    return Fetched(product=product, raw=raw)


def clean_body_html(body_html: str) -> str:
    """Description du produit en texte. Vide si Shopify n'en a pas (body_html: null)."""
    return html_to_text(body_html)


def _decimal(value: str) -> Decimal | None:
    if not value.strip():
        return None
    try:
        amount = Decimal(value.strip())
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount >= 0 else None


def prices(product: ShopifyProduct) -> tuple[Decimal | None, Decimal | None]:
    """Prix le plus bas des variantes, et son prix barré s'il est plus élevé."""
    best: tuple[Decimal, Decimal | None] | None = None
    for variant in product.variants:
        price = _decimal(variant.price)
        if price is not None and (best is None or price < best[0]):
            best = (price, _decimal(variant.compare_at_price))
    if best is None:
        return None, None
    price, compare_at = best
    return price, compare_at if compare_at is not None and compare_at > price else None


def currency(product: ShopifyProduct) -> str | None:
    """Devise annoncée par les variantes, quand la boutique l'indique."""
    for variant in product.variants:
        code = variant.price_currency.strip().upper()
        if len(code) == 3 and code.isalpha():
            return code
    return None


def image_urls(product: ShopifyProduct) -> list[str]:
    images = product.images or ([product.image] if product.image else [])
    return [image.src for image in images if image.src.startswith("https://")]


def summarize_options_for_llm(product: ShopifyProduct) -> str:
    """Options en quelques lignes, même avec des centaines de variantes."""
    lines = []
    for option in product.real_options:
        shown = ", ".join(option.values[:MAX_OPTION_VALUES])
        more = len(option.values) - MAX_OPTION_VALUES
        lines.append(f"{option.name or 'Option'} : {shown}" + (f" (+{more})" if more > 0 else ""))
    amounts = [p for v in product.variants if (p := _decimal(v.price)) is not None]
    if len(product.variants) > 1:
        line = f"{len(product.variants)} variantes"
        if amounts and min(amounts) != max(amounts):
            line += f", prix de {min(amounts)} à {max(amounts)}"
        lines.append(line)
    return "\n".join(lines)
