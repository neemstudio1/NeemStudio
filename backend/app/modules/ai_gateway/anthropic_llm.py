"""Adaptateur LLM : Claude, par le SDK officiel d'Anthropic."""

import time
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import anthropic
from anthropic.types.beta import BetaAssistantMessageParam, BetaMessage, BetaUserMessageParam
from pydantic import BaseModel, ValidationError

from app.modules.ai_gateway.errors import (
    ProviderError,
    ProviderFailed,
    ProviderInvalidInput,
    ProviderRateLimited,
    ProviderTimeout,
)
from app.modules.ai_gateway.interfaces import LLMMessage, LLMProvider, LLMResult, log_call

ATTEMPTS = 3

# Dollars par million de jetons : entrée, sortie (https://claude.com/pricing). Un modèle absent
# d'ici fonctionne, mais son coût est inconnu.
PRICES: dict[str, tuple[Decimal, Decimal]] = {
    "claude-opus-5-5": (Decimal(4), Decimal(20)),
    "claude-opus-5": (Decimal(5), Decimal(25)),
    "claude-opus-4-8": (Decimal(5), Decimal(25)),
    "claude-sonnet-5-5": (Decimal(2), Decimal(10)),
    "claude-sonnet-5": (Decimal(2), Decimal(10)),
}
# Si un filtre de sécurité refuse à tort, l'API relance d'elle-même sur un autre modèle Claude.
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def translate(exc: anthropic.APIError) -> ProviderError:
    detail = type(exc).__name__
    if isinstance(exc, anthropic.APIStatusError):
        detail = f"HTTP {exc.status_code} {exc.request_id or ''}".strip()
    if isinstance(exc, anthropic.RateLimitError):
        return ProviderRateLimited(detail=detail)
    if isinstance(exc, anthropic.APITimeoutError):
        return ProviderTimeout(detail=detail)
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return ProviderFailed(
            "Le service d’IA est momentanément indisponible.",
            code="provider_unavailable",
            retryable=False,
            detail=detail,
        )
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code < 500:
        return ProviderInvalidInput(detail=detail)
    return ProviderFailed(detail=detail)


def _cost(message: BetaMessage) -> Decimal | None:
    price = PRICES.get(message.model)
    if price is None:
        return None
    usage = message.usage
    return (usage.input_tokens * price[0] + usage.output_tokens * price[1]) / 1_000_000


def _total(costs: Sequence[Decimal | None]) -> Decimal | None:
    known = [cost for cost in costs if cost is not None]
    return sum(known, Decimal(0)) if known and len(known) == len(costs) else None


class AnthropicLLM(LLMProvider):
    name = "anthropic"

    def __init__(
        self, api_key: str, model: str, client: anthropic.AsyncAnthropic | None = None
    ) -> None:
        self.model = model
        # Le SDK relance lui-même, avec une attente croissante, les seules erreurs temporaires
        # (réseau, 408, 409, 429, 5xx) : 3 essais au total.
        self.client = client or anthropic.AsyncAnthropic(api_key=api_key, max_retries=ATTEMPTS - 1)

    async def complete(
        self,
        messages: Sequence[LLMMessage],
        schema: type[BaseModel] | None = None,
        *,
        temperature: float | None = None,
        max_tokens: int = 16_000,
    ) -> LLMResult[Any]:
        """`temperature` est ignorée : les modèles Claude actuels la refusent (erreur 400).

        Une réponse qui ne respecte pas `schema` est redemandée (3 essais), puis rejetée ; chaque
        essai est compté dans le coût.
        """
        start = time.perf_counter()
        costs: list[Decimal | None] = []
        error: ProviderError | None = None
        try:
            for _ in range(ATTEMPTS):
                message = await self._call(messages, schema, max_tokens)
                costs.append(_cost(message))
                text = self._text(message)
                try:
                    output = text if schema is None else schema.model_validate_json(text)
                except ValidationError:
                    continue
                return LLMResult(output, message.model, _total(costs))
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

    async def _call(
        self, messages: Sequence[LLMMessage], schema: type[BaseModel] | None, max_tokens: int
    ) -> BetaMessage:
        turns = [
            BetaUserMessageParam(role="user", content=message.content)
            if message.role == "user"
            else BetaAssistantMessageParam(role="assistant", content=message.content)
            for message in messages
            if message.role != "system"
        ]
        options: dict[str, Any] = {}
        system = "\n\n".join(message.content for message in messages if message.role == "system")
        if system:
            options["system"] = system
        if schema is not None:
            options["output_config"] = {
                "format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)}
            }
        if self.model in FALLBACK_MODELS:
            options |= {"fallbacks": "default", "betas": [FALLBACK_BETA]}
        try:
            message: BetaMessage = await self.client.beta.messages.create(
                model=self.model, max_tokens=max_tokens, messages=turns, **options
            )
        except anthropic.APIError as exc:
            raise translate(exc) from exc
        return message

    @staticmethod
    def _text(message: BetaMessage) -> str:
        if message.stop_reason == "refusal":
            raise ProviderInvalidInput(
                "L’IA a refusé de traiter cette demande. Reformulez-la.",
                code="provider_content_refused",
            )
        if message.stop_reason == "max_tokens":
            raise ProviderFailed(
                "La réponse de l’IA était trop longue.",
                code="provider_output_truncated",
                retryable=False,
            )
        return "".join(block.text for block in message.content if block.type == "text")
