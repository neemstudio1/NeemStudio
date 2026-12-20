"""Webhooks des agrégateurs : vérifier la signature et lire de quelle demande il s'agit.

Le contenu n'est jamais cru sur parole : il dit seulement quelle demande relire chez l'agrégateur.
"""

import base64
import binascii
import hashlib
import hmac
import json
import time
from collections.abc import Awaitable, Callable, Mapping
from importlib import import_module
from typing import cast

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.ai_gateway.aggregators import (
    PLACEHOLDER,
    Aggregator,
    Webhook,
    load_aggregators,
)
from app.modules.ai_gateway.http import first

MAX_AGE_S = 300

WebhookReader = Callable[[Aggregator, str, Mapping[str, str], bytes], Awaitable[str]]


def refused() -> AppError:
    return AppError("invalid_signature", "Signature du webhook invalide.", 401)


async def read_webhook(
    name: str, headers: Mapping[str, str], body: bytes, settings: Settings
) -> str:
    """Identifiant de la demande terminée, une fois la signature vérifiée. `headers` ignore la
    casse (celui de Starlette)."""
    aggregator = load_aggregators().get(name)
    secret = settings.AI_WEBHOOK_SECRETS.get(name)
    key = secret.get_secret_value() if secret else ""
    if aggregator and (path := aggregator.adapters.get("webhook")):
        module, _, function = path.partition(":")
        reader = cast(WebhookReader, getattr(import_module(module), function))
        return await reader(aggregator, key, headers, body)
    if aggregator is None or aggregator.webhook is None or not key:
        raise AppError("not_found", "Webhook inconnu.", 404)
    if not is_signed(aggregator.webhook, key, headers, body):
        raise refused()
    try:
        job_id = first(json.loads(body), aggregator.webhook.id)
    except ValueError:
        job_id = None
    if not isinstance(job_id, str | int):
        raise AppError("bad_request", "Identifiant de demande absent.", 400)
    return str(job_id)


def is_signed(spec: Webhook, secret: str, headers: Mapping[str, str], body: bytes) -> bool:
    values = {name: headers.get(header) for name, header in spec.headers.items()}
    if None in values.values():
        return False
    if (stamp := values.get("timestamp")) is not None:
        try:
            if not abs(time.time() - float(stamp)) <= MAX_AGE_S:
                return False
        except ValueError:
            return False
    # latin-1 : chaque octet du corps reste intact.
    parts = values | {"body": body.decode("latin-1")}
    message = PLACEHOLDER.sub(lambda match: parts[match[1]] or "", spec.message).encode("latin-1")
    key = secret.encode()
    if spec.secret_base64:
        key = base64.b64decode(secret.removeprefix("whsec_"))
    digest = hmac.new(key, message, hashlib.sha256).digest()
    return any(
        hmac.compare_digest(digest, _decode(signature.removeprefix(spec.prefix), spec.encoding))
        for signature in headers.get(spec.signature, "").split()
    )


def _decode(signature: str, encoding: str) -> bytes:
    try:
        return bytes.fromhex(signature) if encoding == "hex" else base64.b64decode(signature)
    except (ValueError, binascii.Error):
        return b""
