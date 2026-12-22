"""Lecture de pages et de fichiers d'autres sites, sans jamais atteindre notre réseau interne.

Chaque adresse, redirections comprises, doit être en https et désigner une machine publique :
sinon un lien vers http://169.254.169.254 ou http://localhost ferait lire nos propres services.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from app.modules.products.rules import FailureReason

MAX_REDIRECTS = 5
MAX_PAGE_BYTES = 5_000_000
TIMEOUT = httpx.Timeout(15.0, connect=10.0)
# Beaucoup de boutiques refusent les robots qui ne se présentent pas comme un navigateur.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "fr,en;q=0.8",
}


class ReadFailedError(Exception):
    """La page n'a pas pu être lue. `detail` : pour les journaux, jamais pour le client."""

    def __init__(self, reason: FailureReason, detail: str = "") -> None:
        super().__init__(f"{reason.value}: {detail}")
        self.reason = reason
        self.detail = detail


def normalize_url(raw: str) -> str:
    """https://boutique.com/products/serum?variant=1#avis → https://boutique.com/products/serum"""
    try:
        parts = urlsplit(raw.strip())
        host = (parts.hostname or "").encode("idna").decode("ascii").lower()
        port = parts.port
    except (ValueError, UnicodeError) as exc:
        raise ReadFailedError(FailureReason.INVALID_URL, "adresse illisible") from exc
    if parts.scheme.lower() != "https" or not host or parts.username or parts.password:
        raise ReadFailedError(FailureReason.INVALID_URL, "https et nom de site obligatoires")
    netloc = host if port in (None, 443) else f"{host}:{port}"
    return urlunsplit(("https", netloc, parts.path.rstrip("/"), "", ""))


type Resolver = Callable[[str], Awaitable[list[str]]]


async def resolve(host: str) -> list[str]:
    """Adresses IP d'un nom de site."""
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ReadFailedError(FailureReason.INVALID_URL, "site introuvable") from exc
    return [str(info[4][0]) for info in infos]


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


async def ensure_public(url: str, resolver: Resolver | None = None) -> None:
    """Refuse une adresse qui n'est pas en https ou qui mène à une machine non publique."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or not host:
        raise ReadFailedError(FailureReason.INVALID_URL, "https obligatoire")
    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        addresses = await (resolver or resolve)(host)
    if not addresses or not all(_is_public(address) for address in addresses):
        raise ReadFailedError(FailureReason.INVALID_URL, "adresse interne refusée")


@dataclass(frozen=True, slots=True)
class Fetched:
    url: str  # après redirections
    status: int
    content: bytes
    content_type: str


async def fetch(
    client: httpx.AsyncClient,
    url: str,
    *,
    max_bytes: int = MAX_PAGE_BYTES,
    accept: str = "*/*",
    resolver: Resolver | None = None,
) -> Fetched:
    """GET en suivant les redirections une à une, chacune vérifiée. Les erreurs réseau
    deviennent des ReadFailedError."""
    for _ in range(MAX_REDIRECTS + 1):
        await ensure_public(url, resolver)
        try:
            async with client.stream(
                "GET", url, headers={**HEADERS, "Accept": accept}, follow_redirects=False
            ) as response:
                if response.is_redirect and "location" in response.headers:
                    url = urljoin(url, response.headers["location"])
                    continue
                chunks, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise ReadFailedError(FailureReason.BLOCKED, "fichier trop lourd")
                    chunks.append(chunk)
                return Fetched(
                    url=url,
                    status=response.status_code,
                    content=b"".join(chunks),
                    content_type=response.headers.get("content-type", ""),
                )
        except httpx.TimeoutException as exc:
            raise ReadFailedError(FailureReason.TIMEOUT, type(exc).__name__) from exc
        except httpx.HTTPError as exc:
            raise ReadFailedError(FailureReason.BLOCKED, type(exc).__name__) from exc
    raise ReadFailedError(FailureReason.BLOCKED, "trop de redirections")


def new_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT)
