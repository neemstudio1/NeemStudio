"""Crédits : types de mouvements et prix d'une génération. Seul endroit où on les décide."""

from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from app.modules.catalog.rules import PricingUnit


class CreditEntryType(StrEnum):
    """Mouvements du journal. Le solde affiché au client est balance - reserved."""

    WELCOME = "welcome"  # offerts à l'espace personnel d'un nouveau compte
    GRANT = "grant"  # offerts par un administrateur NEEM
    RESERVE = "reserve"  # mis de côté au lancement d'un job
    CAPTURE = "capture"  # job réussi : la réservation est débitée
    RELEASE = "release"  # job échoué ou annulé : la réservation est rendue
    REFUND = "refund"  # remboursement d'une génération déjà débitée


# Lignes que le client voit dans son historique : celles qui changent son solde.
VISIBLE = (
    CreditEntryType.WELCOME,
    CreditEntryType.GRANT,
    CreditEntryType.CAPTURE,
    CreditEntryType.REFUND,
)

ENTRY_LABEL: dict[CreditEntryType, str] = {
    CreditEntryType.WELCOME: "Crédits de bienvenue",
    CreditEntryType.GRANT: "Crédits offerts",
    CreditEntryType.RESERVE: "Réservation",
    CreditEntryType.CAPTURE: "Génération",
    CreditEntryType.RELEASE: "Réservation rendue",
    CreditEntryType.REFUND: "Remboursement",
}

# Montants permis par type (contrainte CHECK de credit_ledger).
AMOUNTS_SQL = (
    "(entry_type IN ('welcome', 'grant', 'refund') AND delta_balance > 0 AND delta_reserved = 0)"
    " OR (entry_type = 'reserve' AND delta_balance = 0 AND delta_reserved > 0)"
    " OR (entry_type = 'capture' AND delta_balance < 0 AND delta_reserved = delta_balance)"
    " OR (entry_type = 'release' AND delta_balance = 0 AND delta_reserved < 0)"
)

# Un mouvement de réservation se rattache toujours à un essai d'un job.
JOB_SQL = (
    "(entry_type IN ('reserve', 'capture', 'release'))"
    " = (job_id IS NOT NULL AND job_run IS NOT NULL)"
)

TENTH = Decimal("0.1")


def price(cost: Decimal, unit: PricingUnit, quantity: Decimal) -> Decimal:
    """Prix en crédits, arrondi au dixième comme dans le prototype (shotCost()).

    `quantity` : nombre d'images, secondes de vidéo, caractères ou jetons, selon `unit`.
    """
    per = {
        PricingUnit.PER_IMAGE: Decimal(1),
        PricingUnit.PER_5S_VIDEO: Decimal(5),
        PricingUnit.PER_1000_CHARS: Decimal(1000),
        PricingUnit.PER_1000_TOKENS: Decimal(1000),
    }[unit]
    amount = (cost * quantity / per).quantize(TENTH, ROUND_HALF_UP)
    # Une génération n'est jamais gratuite si le modèle ne l'est pas.
    return max(amount, TENTH) if cost > 0 and quantity > 0 else amount


def fmt(amount: Decimal) -> str:
    """Comme à l'écran : « 53,2 », « 1 250 »."""
    amount = amount.normalize()
    places = max(-amount.as_tuple().exponent, 0)  # type: ignore[operator]
    return f"{amount:,.{places}f}".replace(",", "\u202f").replace(".", ",")
