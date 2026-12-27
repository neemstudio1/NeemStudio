"""Crédits : types de mouvements et prix d'une génération. Seul endroit où on les décide."""

from decimal import ROUND_CEILING, Decimal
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


# Combien d'éléments compte une unité de facturation.
UNIT_SIZE = {unit: 1 for unit in PricingUnit} | {
    PricingUnit.PER_1000_CHARS: 1000,
    PricingUnit.PER_1000_TOKENS: 1000,
}


def price(cost: Decimal, unit: PricingUnit, quantity: Decimal | int) -> int:
    """Prix en crédits. Toujours un nombre entier : arrondi au crédit supérieur, minimum 1.

    `quantity` : images, secondes, appels, caractères ou jetons, selon `unit`. Un modèle gratuit
    (coût 0) reste gratuit.
    """
    return int((cost * quantity / UNIT_SIZE[unit]).to_integral_value(ROUND_CEILING))


def unit_price(cost: Decimal, unit: PricingUnit) -> int:
    """Prix d'une unité : une image, un appel, une seconde, 1 000 caractères…"""
    return price(cost, unit, UNIT_SIZE[unit])


def fmt(amount: int) -> str:
    """Comme à l'écran : « 53 », « 1 250 »."""
    return f"{amount:,}".replace(",", "\u202f")
