"""Produits : vocabulaire, limites et conversions de prix. Seul endroit où on les décide."""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum


class PriceStatus(StrEnum):
    TO_CONFIRM = "to_confirm"
    CONFIRMED = "confirmed"


class ExtractionMethod(StrEnum):
    SHOPIFY = "shopify"  # JSON Shopify + texte de la page
    FIRECRAWL = "firecrawl"  # tout autre site
    MANUAL = "manual"  # pas de lecture : fiche remplie à la main


class FailureReason(StrEnum):
    INVALID_URL = "invalid_url"
    TIMEOUT = "timeout"
    BLOCKED = "blocked"  # page refusée, captcha, page d'erreur
    EMPTY = "empty"
    QUOTA_EXCEEDED = "quota_exceeded"
    AI_FAILED = "ai_failed"  # page lue, mais la fiche n'a pas pu être remplie


class ItemStatus(StrEnum):
    VERIFIED = "verified"
    TO_CONFIRM = "to_confirm"
    EXCLUDED = "excluded"


class ItemSource(StrEnum):
    ANALYSIS = "analysis"
    USER = "user"


class ProductSlot(StrEnum):
    """Place d'un média du produit (colonne media.product_slot)."""

    PHOTO_1 = "photo_1"  # la photo du produit
    # Anciennes places, du temps des quatre photos : plus utilisées.
    PHOTO_2 = "photo_2"
    PHOTO_3 = "photo_3"
    PHOTO_4 = "photo_4"
    # Fiche du produit : neuf vues sur une seule image, reprise dans toutes ses vidéos.
    SHEET = "sheet"


# Un produit a une seule photo : affichée partout, et envoyée à l'IA pour créer sa fiche.
PHOTO_SLOTS = (ProductSlot.PHOTO_1,)


class Goal(StrEnum):
    """Objectif du projet (panneau « Cible & format »)."""

    CONVERSION_COD = "conversion_cod"
    AWARENESS = "awareness"
    ORGANIC = "organic"


# Listes de la fiche, rangées dans products.analysis, dans l'ordre d'affichage.
LISTS = ("promise", "ingredients", "benefits", "claims", "objections", "reviews")

MAX_PHOTOS = len(PHOTO_SLOTS)
# Mesures en cm : du petit flacon au meuble.
SIZE_MAX_CM = 1000
MAX_FOUND_IMAGES = 12
MAX_ITEMS = 30  # par liste
PAGE_TEXT_MAX = 40_000
# Même lien lu il y a moins longtemps dans l'espace : on reprend le texte sans relire la page.
REUSE_READING = timedelta(hours=24)

FAILURE_MESSAGE = "Impossible de lire cette page, remplissez la fiche à la main."
FAILURE_MESSAGES: dict[FailureReason, str] = {
    FailureReason.INVALID_URL: "Ce lien n’est pas valide. "
    "Collez l’adresse https:// de la page produit.",
    FailureReason.TIMEOUT: "La page met trop de temps à répondre. " + FAILURE_MESSAGE,
    FailureReason.BLOCKED: "Ce site refuse la lecture automatique. " + FAILURE_MESSAGE,
    FailureReason.EMPTY: "Cette page ne contient pas de description de produit. " + FAILURE_MESSAGE,
    FailureReason.QUOTA_EXCEEDED: "La lecture des pages est momentanément indisponible. "
    + FAILURE_MESSAGE,
    FailureReason.AI_FAILED: "La fiche n’a pas pu être remplie automatiquement. Relancez "
    "l’analyse ou remplissez-la à la main.",
}

# Chiffres après la virgule de chaque devise (ISO 4217). Absente : 2.
_MINOR_DIGITS = {"XOF": 0, "XAF": 0, "GNF": 0, "RWF": 0, "UGX": 0, "JPY": 0, "KRW": 0, "VND": 0}


def minor_digits(currency: str) -> int:
    return _MINOR_DIGITS.get(currency.upper(), 2)


def to_minor(amount: Decimal | float | str, currency: str) -> int | None:
    """« 39.95 » USD → 3995 ; « 25000 » XOF → 25000. None si le montant est illisible."""
    try:
        value = Decimal(str(amount))
    except InvalidOperation:
        return None
    if not value.is_finite() or value < 0:
        return None
    return int((value * 10 ** minor_digits(currency)).quantize(Decimal(1), ROUND_HALF_UP))


def from_minor(amount: int, currency: str) -> Decimal:
    return Decimal(amount) / Decimal(10) ** minor_digits(currency)
