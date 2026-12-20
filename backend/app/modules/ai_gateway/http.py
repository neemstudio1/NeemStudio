"""Dialogue HTTP avec un agrégateur quelconque, guidé par sa description (aggregators.py)."""

import re
from collections.abc import Mapping, Sequence
from typing import Any

import httpx

from app.modules.ai_gateway.aggregators import PLACEHOLDER, Aggregator, Errors
from app.modules.ai_gateway.errors import (
    ProviderError,
    ProviderFailed,
    ProviderInvalidInput,
    ProviderRateLimited,
    ProviderTimeout,
)

# Un type d'erreur est un mot-clé ; un texte libre pourrait reprendre le prompt : jamais loggé.
_KEYWORD = re.compile(r"[\w.:-]{1,60}")


def render(template: Any, variables: Mapping[str, Any]) -> Any:
    """Remplit un gabarit. « {x} » seul garde le type de x ; une valeur vide (None) fait
    disparaître sa clé."""
    if isinstance(template, dict):
        items = {key: render(value, variables) for key, value in template.items()}
        return {key: value for key, value in items.items() if value is not None}
    if isinstance(template, list):
        return [value for item in template if (value := render(item, variables)) is not None]
    if not isinstance(template, str):
        return template
    if whole := PLACEHOLDER.fullmatch(template):
        return variables[whole[1]]
    if any(variables[name] is None for name in PLACEHOLDER.findall(template)):
        return None
    return PLACEHOLDER.sub(lambda match: str(variables[match[1]]), template)


def pick(data: Any, path: str) -> list[Any]:
    """Valeurs trouvées à un chemin : « a.0.b », ou « images.*.url » pour toutes."""
    found = [data]
    for part in path.split("."):
        following: list[Any] = []
        for item in found:
            if part == "*" and isinstance(item, list):
                following += item
            elif isinstance(item, list) and part.isdigit() and int(part) < len(item):
                following.append(item[int(part)])
            elif isinstance(item, dict) and part in item:
                following.append(item[part])
        found = following
    return [item for item in found if item is not None]


def first(data: Any, path: str | None) -> Any:
    return next(iter(pick(data, path)), None) if path else None


def same(value: Any, choices: Sequence[Any]) -> bool:
    """Égalité souple : « SUCCESS » = « success », 1 = « 1 », absent = null."""
    return str(value).lower() in {str(choice).lower() for choice in choices}


def error_types(body: Any, errors: Errors) -> list[str]:
    values = [str(value) for path in errors.paths for value in pick(body, path)]
    return list(dict.fromkeys(value for value in values if _KEYWORD.fullmatch(value)))


def translate(status: int | None, types: Sequence[str], errors: Errors) -> ProviderError:
    """Erreur d'un agrégateur → erreur interne. Le type annoncé l'emporte sur le code HTTP."""
    detail = " ".join([f"HTTP {status}" if status else "échec", *types])

    def announced(meaning: list[str]) -> bool:
        return any(same(kind, meaning) for kind in types)

    if announced(errors.refused):
        return ProviderInvalidInput(
            "Le contenu demandé a été refusé par le modèle d’IA. Modifiez le texte ou l’image.",
            code="provider_content_refused",
            detail=detail,
        )
    if status == 429:
        return ProviderRateLimited(detail=detail)
    if announced(errors.invalid):
        return ProviderInvalidInput(detail=detail)
    if announced(errors.timeout) or status in (408, 504):
        return ProviderTimeout(detail=detail)
    if announced(errors.temporary):
        return ProviderFailed(detail=detail)
    if status in (401, 402, 403):  # clé refusée ou solde épuisé : à corriger par nous
        return unavailable(detail)
    if status is not None and 400 <= status < 500:
        return ProviderInvalidInput(detail=detail)
    return ProviderFailed(detail=detail)


def unavailable(detail: str) -> ProviderError:
    return ProviderFailed(
        "Le service d’IA est momentanément indisponible.",
        code="provider_unavailable",
        retryable=False,
        detail=detail,
    )


class AggregatorClient:
    """Envoie une demande et contrôle la réponse. La clé ne sort d'ici que dans les en-têtes."""

    def __init__(self, aggregator: Aggregator, key: str) -> None:
        self.aggregator = aggregator
        self.auth: dict[str, str] = render(aggregator.auth, {"key": key})

    async def send(
        self,
        method: str,
        url: str,
        *,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
        repeatable: bool = True,
    ) -> httpx.Response:
        """`repeatable` False : restée sans réponse, la demande a peut-être été acceptée ; la
        refaire pourrait payer deux fois."""
        address = httpx.URL(url).copy_merge_params(query or {})
        try:
            async with httpx.AsyncClient(timeout=self.aggregator.timeout_s) as client:
                return await client.request(
                    method, address, json=json, headers={**self.auth, **(headers or {})}
                )
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise ProviderFailed(detail=type(exc).__name__) from exc
        except httpx.TransportError as exc:
            error = ProviderTimeout if isinstance(exc, httpx.TimeoutException) else ProviderFailed
            raise error(retryable=repeatable, detail=type(exc).__name__) from exc

    def read(self, response: httpx.Response) -> Any:
        """Corps JSON d'une réponse réussie ; lève l'erreur interne correspondante sinon."""
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.is_error:
            raise self.error(response.status_code, body)
        if body is None:
            raise ProviderFailed(detail="réponse illisible")
        if check := self.aggregator.success:
            code = first(body, check.path)
            if not same(code, check.values):
                status = int(code) if str(code).isdigit() and 400 <= int(code) < 600 else None
                raise self.error(status, body)
        return body

    def error(self, status: int | None, body: Any) -> ProviderError:
        errors = self.aggregator.errors
        return translate(status, error_types(body, errors), errors)
