"""Textes par n'importe quel agrégateur décrit dans aggregators/*.yaml."""

import asyncio
import base64
import json
import re
import time
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ValidationError

from app.modules.ai_gateway.aggregators import Aggregator, Llm, ModelSpec
from app.modules.ai_gateway.errors import ProviderError, ProviderFailed, ProviderInvalidInput
from app.modules.ai_gateway.http import AggregatorClient, first, pick, render, same
from app.modules.ai_gateway.interfaces import LLMMessage, LLMProvider, LLMResult, log_call

ATTEMPTS = 3
BACKOFF_S = 1.0

_FENCE = re.compile(r"\s*```(?:json)?\s*(.*?)\s*```\s*", re.DOTALL)
_STRUCTURE = {
    *("$ref", "$defs", "type", "properties", "items", "enum", "const"),
    *("anyOf", "allOf", "oneOf", "description"),
}


def strict_schema(schema: Any) -> Any:
    """Schéma JSON réduit à ce que tous les agrégateurs acceptent : tout est obligatoire, rien en
    plus. Les limites (longueurs, bornes) passent dans la description ; Pydantic les contrôle de
    toute façon à la réception."""
    if not isinstance(schema, dict):
        return schema
    result: dict[str, Any] = {}
    limits = []
    for key, value in schema.items():
        if key in ("properties", "$defs"):
            result[key] = {name: strict_schema(item) for name, item in value.items()}
        elif key in ("anyOf", "allOf", "oneOf"):
            result[key] = [strict_schema(item) for item in value]
        elif key == "items":
            result[key] = strict_schema(value)
        elif key in _STRUCTURE:
            result[key] = value
        elif key not in ("title", "default", "examples", "required", "additionalProperties"):
            limits.append(f"{key}: {value}")
    if limits:
        result["description"] = " ".join(
            filter(None, (result.get("description"), f"({', '.join(limits)})"))
        )
    if result.get("type") == "object":
        result |= {"required": list(result.get("properties", {})), "additionalProperties": False}
    return result


class HttpLLM(LLMProvider):
    """Une IA de texte appelée en HTTP, décrite par la section llm d'aggregators/<nom>.yaml.

    Le même code sert pour Gemini, Claude ou un agrégateur : seul le fichier YAML change
    (adresse, forme de la demande, où lire la réponse, tarif).
    """

    def __init__(self, aggregator: Aggregator, model: str, key: str) -> None:
        if aggregator.llm is None:
            raise ValueError(f"{aggregator.name} : section llm absente")
        self.name = aggregator.name
        self.model = model
        self.spec = aggregator.models.get(model, ModelSpec())
        self.llm: Llm = aggregator.llm
        self.client = AggregatorClient(aggregator, key)

    async def complete(
        self,
        messages: Sequence[LLMMessage],
        schema: type[BaseModel] | None = None,
        *,
        temperature: float | None = None,
        max_tokens: int = 16_000,
    ) -> LLMResult[Any]:
        """3 essais au plus : après une erreur temporaire (attente croissante) ou une réponse qui
        ne respecte pas `schema`. Chaque réponse reçue est comptée dans le coût."""
        body = self._body(messages, schema, temperature, max_tokens)
        start = time.perf_counter()
        costs: list[Decimal | None] = []
        error: ProviderError | None = None
        try:
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    text = await self._call(body, costs)
                except ProviderError as exc:
                    if not exc.retryable or attempt == ATTEMPTS:
                        raise
                    await asyncio.sleep(BACKOFF_S * 2 ** (attempt - 1))
                    continue
                if schema is None:
                    return LLMResult(text, self.model, _total(costs))
                fenced = _FENCE.fullmatch(text)
                try:
                    output = schema.model_validate_json(fenced[1] if fenced else text)
                except ValidationError:
                    continue
                return LLMResult(output, self.model, _total(costs))
            raise ProviderFailed(code="provider_invalid_output", detail="schéma non respecté")
        except ProviderError as exc:
            error = exc
            raise
        finally:
            log_call(
                provider=self.name,
                model=self.model,
                status="failed" if error else "succeeded",
                duration_s=time.perf_counter() - start,
                real_cost=_total(costs),
                error=error,
            )

    def _body(
        self,
        messages: Sequence[LLMMessage],
        schema: type[BaseModel] | None,
        temperature: float | None,
        max_tokens: int,
    ) -> dict[str, Any]:
        """Construit la demande HTTP à partir du modèle de corps du YAML (llm.body).

        Les consignes (messages « system ») vont là où le fournisseur les attend : un message
        ou un champ à part (llm.system). Le schéma de réponse est ajouté par llm.schema_body ;
        sans lui, il est écrit dans les consignes.
        """
        llm = self.llm
        system = [message.content for message in messages if message.role == "system"]
        json_schema = strict_schema(schema.model_json_schema()) if schema else None
        if json_schema and not llm.schema_body:
            system.append(
                "Réponds uniquement par un objet JSON conforme à ce schéma, sans aucun autre "
                f"texte :\n{json.dumps(json_schema, ensure_ascii=False)}"
            )
        consigne = "\n\n".join(system) or None
        turns = [message for message in messages if message.role != "system"]
        if consigne and llm.system == "message":
            turns = [LLMMessage("system", consigne), *turns]
        variables = {
            "model": self.model,
            "system": consigne if llm.system == "field" else None,
            "messages": [self._message(message) for message in turns],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "schema": json_schema,
        }
        template = merge(llm.body, llm.schema_body) if json_schema else llm.body
        body: dict[str, Any] = render(template, variables)
        return body

    def _message(self, message: LLMMessage) -> Any:
        role = self.llm.roles.get(message.role, message.role)
        if not message.images:
            return render(self.llm.message, {"role": role, "content": message.content})
        shape = self.llm.with_images
        parts = [render(shape.text, {"content": message.content})]
        for image in message.images:
            parts.append(render(shape.image, {"data": base64.b64encode(image).decode()}))
        return render(shape.message, {"role": role, "parts": parts})

    async def _call(self, body: dict[str, Any], costs: list[Decimal | None]) -> str:
        """Envoie la demande, note son coût, et renvoie le texte de la réponse.

        Refus du modèle (contenu) ou réponse coupée (trop longue) : erreur explicite.
        """
        llm = self.llm
        url = render(llm.url, {"model": self.model})
        response = await self.client.send("POST", url, json=body, headers=llm.headers)
        answer = self.client.read(response)
        costs.append(self._cost(answer))
        stop = first(answer, llm.stop)
        if stop is not None and same(stop, llm.refused):
            raise ProviderInvalidInput(
                "L’IA a refusé de traiter cette demande. Reformulez-la.",
                code="provider_content_refused",
            )
        if stop is not None and same(stop, llm.truncated):
            raise ProviderFailed(
                "La réponse de l’IA était trop longue.",
                code="provider_output_truncated",
                retryable=False,
            )
        return "".join(str(part) for part in pick(answer, llm.text))

    def _cost(self, answer: Any) -> Decimal | None:
        """Ce que l'agrégateur annonce, sinon les jetons lus et écrits x leur tarif."""
        billed = first(answer, self.llm.cost)
        if isinstance(billed, int | float) and not isinstance(billed, bool):
            return Decimal(str(billed))
        read, written = first(answer, self.llm.tokens_in), first(answer, self.llm.tokens_out)
        prices = self.spec.price_in, self.spec.price_out
        if not (isinstance(read, int) and isinstance(written, int)) or None in prices:
            return None
        return (read * (prices[0] or 0) + written * (prices[1] or 0)) / Decimal(1_000_000)


def merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in extra.items():
        current = result.get(key)
        both = isinstance(current, dict) and isinstance(value, dict)
        result[key] = merge(current, value) if both else value  # type: ignore[arg-type]
    return result


def _total(costs: Sequence[Decimal | None]) -> Decimal | None:
    known = [cost for cost in costs if cost is not None]
    return sum(known, Decimal(0)) if known and len(known) == len(costs) else None
