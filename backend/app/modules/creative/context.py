"""Ce que reçoit le gabarit de script : seulement la fiche validée à l'étape Produit.

Informations « vérifiées » uniquement (une information à confirmer que l'utilisateur confirme
devient vérifiée) ; jamais d'allégation exclue ; le prix seulement s'il est confirmé.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.modules.catalog.profile import Profile
from app.modules.catalog.rules import SCRIPT_KIND_LABEL, ScriptKind
from app.modules.creative.rules import (
    DEFAULT_DURATION_S,
    VOICE_PARTIES,
    allowed_roles,
    max_words,
)
from app.modules.products.models import Product
from app.modules.products.rules import ItemStatus, PriceStatus, from_minor
from app.modules.products.shopify_repository import parse, summarize_options_for_llm
from app.modules.projects.models import Project

GOAL_LABEL = {
    "conversion_cod": "Conversion, paiement à la livraison",
    "awareness": "Notoriété",
    "organic": "Contenu organique",
}
# Libellés des listes de la fiche, tels que le gabarit les reçoit.
SHEET_LISTS = {
    "promise": "promesse",
    "benefits": "benefices",
    "ingredients": "ingredients",
    "claims": "allegations",
    "objections": "objections",
    "reviews": "avis",
}
_CURRENCY = (
    r"(fcfa|f\s?cfa|cfa|xof|xaf|francs?|€|eur|euros?|\$|usd|dollars?|₦|ngn|naira|ghs|cedis?)"
)


@dataclass(frozen=True, slots=True)
class Brief:
    """Le « brief » d'un projet : tout ce que l'IA doit savoir pour écrire le script, et ce
    que le contrôle doit vérifier dans sa réponse (allégations exclues, prix confirmé ou non).
    Construit par build() ; jamais enregistré, recalculé à chaque génération."""

    kind: ScriptKind
    studio: str
    # Consignes d'écriture du Studio (studios.script_prompt) ; None : pas encore rédigées.
    studio_prompt: str | None
    # Rôles proposés au gabarit : {key, label, description}.
    roles: list[dict[str, str]]
    allowed: tuple[str, ...]
    target_s: int
    settings: dict[str, Any]
    product: dict[str, Any]
    price: Decimal | None
    price_confirmed: bool
    # Textes qui ne doivent jamais apparaître : allégations exclues.
    excluded: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def role_labels(self) -> dict[str, str]:
        """Clé du rôle → son nom à l'écran : {"h1": "Hôte principal", …}."""
        return {r["key"]: r["label"] for r in self.roles}

    def to_prompt(self) -> dict[str, Any]:
        """Le brief tel que l'IA le reçoit (en JSON, entre balises <brief>), avec des clés en
        français ; les valeurs vides sont retirées."""
        brief: dict[str, Any] = {
            "studio": self.studio,
            "format": SCRIPT_KIND_LABEL[self.kind],
            "roles": self.roles,
            "marche": self.settings.get("market"),
            "langue": self.settings.get("language") or "Français",
            "public": self.settings.get("audience"),
            "offre": self.settings.get("offer"),
            "objectif": GOAL_LABEL.get(str(self.settings.get("goal"))),
            "duree_cible_s": self.target_s,
            "mots_max": max_words(self.target_s),
            "produit": self.product,
        }
        return {k: v for k, v in brief.items() if v not in (None, "", [], {})}


def _roles(kind: ScriptKind, profile: Profile) -> list[dict[str, str]]:
    """Personnages que l'IA peut faire parler : les rôles du Studio (son « profile » dans le
    catalogue). Aucun pour la voix off."""
    keys = allowed_roles(kind, [r.key for r in profile.roles])
    if kind is ScriptKind.VOICE and not profile.roles:
        return [{"key": k, "label": VOICE_PARTIES[k], "description": ""} for k in keys]
    return [
        {"key": r.key, "label": r.label, "description": r.description}
        for r in profile.roles
        if r.key in keys
    ]


def _options(product: Product, price_confirmed: bool) -> str | None:
    """Déclinaisons du produit Shopify (tailles, couleurs…) en quelques lignes ; sans leurs
    prix tant que le prix n'est pas confirmé."""
    fetched = parse(product.raw_payload or {})
    if fetched is None:
        return None
    summary = summarize_options_for_llm(fetched.product)
    if not price_confirmed:  # les prix des variantes ne sont pas confirmés non plus
        summary = re.sub(r", prix de [^\n]*", "", summary)
    return summary or None


def _price_text(amount: Decimal, currency: str) -> str:
    """Prix lisible : 25000 XOF → « 25 000 XOF »."""
    whole = f"{amount:,.2f}".replace(",", " ").removesuffix(".00").replace(".", ",")
    return f"{whole} {currency}"


def build(
    project: Project,
    product: Product | None,
    profile: Profile,
    studio: str,
    studio_prompt: str | None = None,
) -> Brief:
    """Prépare le brief d'un projet à partir de sa fiche produit, de ses réglages (marché,
    langue, offre…) et du profil de son Studio.

    De la fiche, ne passent que les lignes « vérifiées ». Les lignes exclues sont gardées à
    part (excluded) pour vérifier qu'elles ne ressortent pas. Les notes de l'encadré
    « À savoir » sont écrites ici (prix non confirmé, lignes exclues ou à confirmer…).
    """
    kind = profile.script_kind
    roles = _roles(kind, profile)
    settings = dict(project.settings)
    target = project.target_duration_s or DEFAULT_DURATION_S
    sheet: dict[str, Any] = {}
    notes: list[str] = []
    excluded: list[str] = []
    price: Decimal | None = None
    confirmed = False
    if product is not None:
        sheet = {
            "nom": product.name,
            "marque": product.brand_name,
            "categorie": product.category,
        }
        to_confirm = 0
        for name, label in SHEET_LISTS.items():
            items = (product.analysis or {}).get(name) or []
            sheet[label] = [i["text"] for i in items if i.get("status") == ItemStatus.VERIFIED]
            excluded += [i["text"] for i in items if i.get("status") == ItemStatus.EXCLUDED]
            to_confirm += sum(i.get("status") == ItemStatus.TO_CONFIRM for i in items)
        if product.price_amount is not None and product.price_currency:
            price = from_minor(product.price_amount, product.price_currency)
            confirmed = product.price_status == PriceStatus.CONFIRMED
            if confirmed:
                sheet["prix"] = _price_text(price, product.price_currency)
            else:
                notes.append("Le prix n’est pas confirmé : il n’apparaît dans aucune réplique.")
        sheet["options"] = _options(product, confirmed)
        sheet = {k: v for k, v in sheet.items() if v not in (None, "", [])}
        if excluded:
            notes.append(
                f"{len(excluded)} allégation(s) exclue(s) à l’étape Produit : "
                "jamais utilisées dans le script."
            )
        if to_confirm:
            notes.append(
                f"{to_confirm} information(s) encore « à confirmer » ne sont pas utilisées : "
                "confirmez-les à l’étape Produit pour qu’elles servent."
            )
    if not settings.get("offer"):
        notes.append("Aucune offre renseignée : l’appel à l’action reste général.")
    return Brief(
        kind=kind,
        studio=studio,
        studio_prompt=studio_prompt,
        roles=roles,
        allowed=tuple(r["key"] for r in roles),
        target_s=target,
        settings=settings,
        product=sheet,
        price=price,
        price_confirmed=confirmed,
        excluded=excluded,
        notes=notes,
    )


# ── Ce qui ne doit jamais sortir ────────────────────────────────────────────


def normalize(text: str) -> str:
    """Minuscules, sans accents ni ponctuation : pour chercher un texte dans un autre."""
    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", plain))


def _amount_pattern(price: Decimal) -> re.Pattern[str]:
    """« 25000 », « 25 000 », « 25.000 », « 25,000 », « 39,95 »…"""
    whole, _, cents = f"{price:.2f}".partition(".")
    groups: list[str] = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    body = r"[\s.,  ]?".join(groups)
    decimals = "" if cents == "00" else rf"([.,]{cents})?"
    return re.compile(rf"(?<!\d){body}{decimals}(?!\d)")


def problems(brief: Brief, texts: list[str]) -> list[str]:
    """Allégations exclues ou prix non confirmé trouvés dans ces textes."""
    found = []
    plain = [normalize(t) for t in texts]
    for claim in brief.excluded:
        needle = normalize(claim)
        if needle and any(needle in t for t in plain):
            found.append(f"allégation exclue reprise : « {claim} »")
    if not brief.price_confirmed:
        # Un petit montant seul (« 3 ») se confond avec « 3 gouttes » : il faut alors la devise.
        amount = (
            _amount_pattern(brief.price) if brief.price is not None and brief.price >= 100 else None
        )
        money = re.compile(rf"\d[\d\s.,  ]*\s?{_CURRENCY}(?!\w)|{_CURRENCY}\s?\d", re.I)
        for text in texts:
            if (amount and amount.search(text)) or money.search(text):
                found.append(f"prix non confirmé cité : « {text} »")
    return found
