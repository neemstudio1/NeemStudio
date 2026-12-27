"""Compare les coûts notés dans data/models.yaml avec les prix actuels de fal.ai.

Ne modifie rien : si un prix a bougé, corriger models.yaml puis relancer scripts/seed_catalog.py.
Depuis backend/, avec AI_KEYS__FAL dans .env (la lecture des prix est gratuite) :
    uv run python -m app.scripts.check_model_prices
"""

import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

import httpx

from app.core.config import Settings, get_settings
from app.modules.catalog.rules import PricingUnit
from app.modules.catalog.seed import ModelEntry, load_catalog
from app.modules.credits.rules import unit_price

PRICING_URL = "https://api.fal.ai/v1/models/pricing"
MODEL_PAGE = "https://fal.ai/models/"
BATCH = 50  # modèles par demande, au plus
# Unités internes de fal.ai : leur prix ne se compare pas à celui d'une image ou d'une seconde.
OPAQUE_UNITS = {"units", "1000 tokens", "compute seconds"}
UNIT = {PricingUnit.PER_IMAGE: "image", PricingUnit.PER_CALL: "appel"}


@dataclass(frozen=True, slots=True)
class Line:
    model: ModelEntry
    # Prix annoncé par fal.ai pour ce modèle ; None : inconnu.
    current: Decimal | None
    # « 2 / image » : prix entier ; « 0.819 / s » : taux, arrondi sur la durée de la vidéo.
    credits: str
    # Plusieurs qualités, un seul prix annoncé : seule la moins chère peut être comparée.
    comparable: bool

    @property
    def gap(self) -> Decimal | None:
        if self.current is None or not self.comparable:
            return None
        return self.current - (self.model.provider_cost_usd or Decimal(0))


def endpoint_of(model: ModelEntry) -> str | None:
    """Nom du modèle chez fal.ai, tiré de sa page (les vidéos n'ont pas encore de provider_ref)."""
    url = model.source_url or ""
    return url.removeprefix(MODEL_PAGE) if url.startswith(MODEL_PAGE) else None


async def read_prices(endpoints: Sequence[str], key: str) -> dict[str, Decimal]:
    prices: dict[str, Decimal] = {}
    async with httpx.AsyncClient(timeout=30, headers={"Authorization": f"Key {key}"}) as client:
        for start in range(0, len(endpoints), BATCH):
            batch = ",".join(endpoints[start : start + BATCH])
            response = await client.get(PRICING_URL, params={"endpoint_id": batch})
            response.raise_for_status()
            for price in response.json()["prices"]:
                if price["currency"] == "USD" and price.get("unit") not in OPAQUE_UNITS:
                    prices[price["endpoint_id"]] = Decimal(str(price["unit_price"]))
    return prices


def _credits(model: ModelEntry, settings: Settings) -> str:
    rate = model.credit_cost(settings)
    if model.pricing_unit is PricingUnit.PER_SECOND:
        return f"{rate.normalize():f} / s"
    return f"{unit_price(rate, model.pricing_unit)} / {UNIT.get(model.pricing_unit, 'unité')}"


def compare(
    models: Sequence[ModelEntry], prices: dict[str, Decimal], settings: Settings
) -> list[Line]:
    cheapest: dict[str, Decimal] = {}
    for model in models:
        endpoint, cost = endpoint_of(model), model.provider_cost_usd
        if endpoint and cost is not None:
            cheapest[endpoint] = min(cost, cheapest.get(endpoint, cost))
    return [
        Line(
            model=model,
            current=prices.get(endpoint),
            credits=_credits(model, settings),
            comparable=model.provider_cost_usd == cheapest[endpoint],
        )
        for model in models
        if (endpoint := endpoint_of(model)) and model.provider_cost_usd is not None
    ]


def report(lines: Sequence[Line]) -> str:
    rows = [("Modèle", "Usage", "Qualité", "Coût noté $", "Coût fal $", "Écart $", "Crédits")]
    for line in lines:
        gap = line.gap
        rows.append(
            (
                line.model.name,
                line.model.kind.value,
                line.model.quality.value if line.model.quality else "—",
                f"{line.model.provider_cost_usd}",
                "inconnu" if line.current is None else f"{line.current}",
                "?" if gap is None else f"{gap:+}" if gap else "0",
                line.credits,
            )
        )
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    text = [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]
    changed = [line for line in lines if line.gap]
    text.append("")
    text.append(
        f"{len(changed)} prix à corriger dans data/models.yaml."
        if changed
        else "Aucun écart sur les prix que fal.ai annonce."
    )
    if any(not line.comparable for line in lines):
        text.append(
            "« ? » : fal.ai n'annonce pas le prix de chaque qualité. Le lire sur la page du modèle "
            "(source_url)."
        )
    return "\n".join(text)


async def main() -> int:
    settings = get_settings()
    secret = settings.AI_KEYS.get("fal")
    if secret is None or not secret.get_secret_value():
        print("Clé manquante : ajouter AI_KEYS__FAL=… dans backend/.env")
        return 1
    models = load_catalog().models
    endpoints = sorted({name for model in models if (name := endpoint_of(model))})
    try:
        prices = await read_prices(endpoints, secret.get_secret_value())
    except httpx.HTTPStatusError as exc:
        print(f"fal.ai a répondu HTTP {exc.response.status_code} : prix non vérifiés.")
        return 1
    except httpx.HTTPError as exc:
        print(f"fal.ai injoignable ({type(exc).__name__}) : prix non vérifiés.")
        return 1
    print(report(compare(models, prices, settings)))
    return 0


if __name__ == "__main__":
    # Console Windows : accents et symboles.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(asyncio.run(main()))
