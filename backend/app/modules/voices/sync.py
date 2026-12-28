"""Import des voix d'ElevenLabs : celles du compte, puis toute la bibliothèque partagée.

Lecture gratuite, aucune voix n'est générée. Relançable : une voix est retrouvée par
(provider, provider_voice_id), son id ne change jamais. Une voix qui n'est plus dans la liste, ou
qui ne remplit plus les conditions (tarif normal, préavis, extrait), est désactivée.

ElevenLabs limite le rythme : environ 290 pages, une dizaine de minutes.
"""

import asyncio
import re
from collections.abc import AsyncIterator, Callable, Iterable
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.talents.rules import Gender
from app.modules.voices.models import Voice
from app.modules.voices.rules import (
    ACCENT_MAX,
    COMPLETE_FROM,
    DESCRIPTION_MAX,
    MAX_RATE,
    MIN_NOTICE_DAYS,
    NAME_MAX,
    PROVIDER,
    URL_MAX,
    VoiceAge,
    VoiceUse,
)

API_URL = "https://api.elevenlabs.io"
PAGE_SIZE = 100
MAX_TRIES = 12

Json = dict[str, Any]


def _clean(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).replace("\x00", "").strip()[:limit]


def _member[E: (Gender, VoiceAge, VoiceUse)](enum: type[E], value: Any) -> E | None:
    """La valeur de l'énumération ; None si elle est vide ou inconnue."""
    try:
        return enum(str(value or "").strip().lower().replace("-", "_"))
    except ValueError:
        return None


def _row(raw: Json, labels: Json, name: str, popularity: int) -> Json | None:
    """Ligne de la table voices ; None si la voix n'a ni extrait, ni langue."""
    preview = str(raw.get("preview_url") or "")
    codes = [labels.get("language"), *(v.get("language") for v in raw["verified_languages"] or [])]
    languages = [c for c in dict.fromkeys(codes) if c and re.fullmatch(r"[a-z]{2,3}", c)]
    if not (preview.startswith("https://") and len(preview) <= URL_MAX and languages and name):
        return None
    return {
        "provider": PROVIDER,
        "provider_voice_id": raw["voice_id"],
        "name": name,
        "description": _clean(raw.get("description"), DESCRIPTION_MAX),
        "gender": _member(Gender, labels.get("gender")),
        "age": _member(VoiceAge, labels.get("age")),
        "use": _member(VoiceUse, labels.get("use_case")),
        "accent": _clean(labels.get("accent"), ACCENT_MAX).lower() or None,
        "languages": languages,
        "preview_url": preview,
        "popularity": popularity,
        "is_active": True,
    }


def shared_voice(raw: Json) -> Json | None:
    """Voix de la bibliothèque partagée, si elle est au tarif normal et avec préavis."""
    if (raw.get("rate") or 1) > MAX_RATE or raw.get("fiat_rate"):
        return None
    if (raw.get("notice_period") or 0) < MIN_NOTICE_DAYS:
        return None
    return _row(
        {"verified_languages": None, **raw},
        raw,
        _clean(raw.get("name"), NAME_MAX),
        max(0, int(raw.get("usage_character_count_1y") or 0)),
    )


def account_voice(raw: Json) -> Json | None:
    """Voix fournie d'office par ElevenLabs (« premade »). Les voix ajoutées au compte depuis la
    bibliothèque arrivent avec elle ; les clones du compte ne sont pas publics."""
    if raw.get("category") != "premade":
        return None
    return _row(
        {"verified_languages": None, **raw},
        raw.get("labels") or {},
        _clean(raw.get("name"), NAME_MAX),
        0,
    )


class ElevenLabs:
    """Lecture des listes de voix, au rythme accepté par ElevenLabs."""

    def __init__(self, key: str, *, retry_s: float = 2) -> None:
        self.retry_s = retry_s
        self.client = httpx.AsyncClient(base_url=API_URL, headers={"xi-api-key": key}, timeout=60)

    async def __aenter__(self) -> "ElevenLabs":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.client.aclose()

    async def _get(self, path: str, params: Json) -> Json:
        for attempt in range(MAX_TRIES):
            try:
                response = await self.client.get(path, params=params)
            except httpx.TransportError:
                if attempt == MAX_TRIES - 1:
                    raise
            else:
                if response.status_code != 429 and response.status_code < 500:
                    response.raise_for_status()
                    body: Json = response.json()
                    return body
                if attempt == MAX_TRIES - 1:
                    response.raise_for_status()
            await asyncio.sleep(self.retry_s * min(attempt + 1, 5))
        raise AssertionError("inatteignable")

    async def account(self) -> list[Json]:
        voices: list[Json] = []
        params: Json = {"page_size": PAGE_SIZE}
        while True:
            body = await self._get("/v2/voices", params)
            voices += body["voices"]
            if not body.get("has_more") or not body.get("next_page_token"):
                return voices
            params["next_page_token"] = body["next_page_token"]

    async def shared(self) -> AsyncIterator[tuple[list[Json], int]]:
        """Pages de la bibliothèque et son total. Des plus récentes aux plus anciennes : une voix
        publiée pendant la lecture décale la suite sans créer de trou."""
        page = 0
        while True:
            body = await self._get(
                "/v1/shared-voices",
                {"page_size": PAGE_SIZE, "page": page, "sort": "created_date"},
            )
            if body["voices"]:
                yield body["voices"], int(body.get("total_count") or 0)
            if not body.get("has_more") or not body["voices"]:
                return
            page += 1


@dataclass
class SyncReport:
    received: int = 0
    kept: int = 0
    deactivated: int = 0
    # Faux : liste incomplète, rien n'a été désactivé.
    complete: bool = False


async def _save(db: AsyncSession, rows: Iterable[Json]) -> int:
    # Une même voix deux fois dans une commande : PostgreSQL refuse, on garde la dernière.
    values = list({row["provider_voice_id"]: row for row in rows}.values())
    if not values:
        return 0
    statement = insert(Voice).values(values)
    changes = {
        name: statement.excluded[name]
        for name in values[0]
        if name not in ("provider", "provider_voice_id")
    }
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=["provider", "provider_voice_id"],
            set_={**changes, "updated_at": func.now()},
        )
    )
    return len(values)


async def sync_voices(
    sessions: async_sessionmaker[AsyncSession],
    source: ElevenLabs,
    progress: Callable[[int, int], None] = lambda _received, _total: None,
) -> SyncReport:
    """Met la table voices à l'image d'ElevenLabs. Une transaction par page : une coupure garde
    ce qui est déjà reçu, il suffit de relancer."""
    report = SyncReport()
    seen: set[str] = set()
    kept: set[str] = set()

    async def save(rows: list[Json]) -> None:
        async with sessions() as db, db.begin():
            await _save(db, rows)
        kept.update(row["provider_voice_id"] for row in rows)

    await save([row for raw in await source.account() if (row := account_voice(raw))])
    total = 0
    async for page, total in source.shared():
        seen.update(raw["voice_id"] for raw in page)
        await save([row for raw in page if (row := shared_voice(raw))])
        progress(len(seen), total)

    report.received, report.kept = len(seen), len(kept)
    report.complete = total > 0 and len(seen) >= total * COMPLETE_FROM
    if report.complete:
        async with sessions() as db, db.begin():
            known = await db.execute(
                select(Voice.id, Voice.provider_voice_id).where(
                    Voice.provider == PROVIDER, Voice.is_active
                )
            )
            gone = [voice_id for voice_id, ref in known.tuples() if ref not in kept]
            for start in range(0, len(gone), 1000):
                await db.execute(
                    update(Voice)
                    .where(Voice.id.in_(gone[start : start + 1000]))
                    .values(is_active=False)
                )
            report.deactivated = len(gone)
    return report
