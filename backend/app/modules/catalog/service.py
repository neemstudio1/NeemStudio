"""Lecture du catalogue, gardée 5 min en mémoire (le catalogue change rarement).

Le cache vit dans chaque processus de l'API. invalidate_cache() le vide : le back-office (J29)
l'appellera après chaque modification. Un seed lancé à part est donc visible au plus 5 min après.
"""

import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.catalog.models import AdFormat, AiModel, Studio
from app.modules.catalog.profile import Profile
from app.modules.catalog.rules import (
    DEFAULT_PROFILE_STUDIO_ID,
    PROJECT_STEPS,
    RECOMMENDED,
    FormatChannel,
    ModelKind,
    PricingUnit,
    StudioCategory,
    effective_steps,
)
from app.modules.catalog.schemas import (
    AdFormatOut,
    AiModelOut,
    ProfileOut,
    RoleOut,
    SettingOut,
    StepOut,
    StudioOut,
)
from app.modules.catalog.seed import image_key
from app.modules.credits.rules import unit_price
from app.modules.media.storage import StorageBackend

CACHE_TTL_SECONDS = 300.0

_cache: dict[str, tuple[float, Any]] = {}


def invalidate_cache() -> None:
    _cache.clear()


async def _cached[T](key: str, load: Callable[[], Awaitable[T]]) -> T:
    now = time.monotonic()
    hit = _cache.get(key)
    if hit is not None and now - hit[0] < CACHE_TTL_SECONDS:
        value: T = hit[1]
        return value
    value = await load()
    _cache[key] = (now, value)
    return value


def studio_profile(studio: Studio, default: dict[str, Any] | None) -> tuple[Profile, bool]:
    """Profil du Studio, ou celui du Studio UGC s'il n'en a pas (comme profileOf())."""
    if studio.profile is not None:
        return Profile.model_validate(studio.profile), False
    if default is None:
        raise RuntimeError(f"profil du Studio {DEFAULT_PROFILE_STUDIO_ID} absent : lancer le seed")
    return Profile.model_validate(default), True


def _url(storage: StorageBackend, key: str | None) -> str | None:
    return storage.public_url(key) if key else None


def _studio_out(
    studio: Studio, default: dict[str, Any] | None, storage: StorageBackend
) -> StudioOut:
    profile, inherited = studio_profile(studio, default)
    steps = effective_steps(studio.steps, profile.casting)
    return StudioOut(
        id=studio.id,
        name=studio.name,
        description=studio.description,
        format_code=studio.format_code,
        image_url=_url(storage, studio.image_key),
        categories=[StudioCategory(category) for category in studio.categories],
        is_hot=studio.is_hot,
        steps=[
            StepOut(
                key=step,
                label=PROJECT_STEPS[step].label,
                description=PROJECT_STEPS[step].description,
            )
            for step in steps
        ],
        profile=ProfileOut(
            casting=profile.casting,
            roles=[RoleOut(**role.model_dump()) for role in profile.roles],
            script_kind=profile.script_kind,
            script_label=profile.script_label,
            settings=[
                SettingOut(
                    label=setting.label, image_url=storage.public_url(image_key(setting.image))
                )
                for setting in profile.settings
            ],
            inherited=inherited,
        ),
    )


async def _all_studios(db: AsyncSession, storage: StorageBackend) -> list[StudioOut]:
    async def load() -> list[StudioOut]:
        rows = (await db.scalars(select(Studio).order_by(Studio.sort_order, Studio.name))).all()
        default = next((row.profile for row in rows if row.id == DEFAULT_PROFILE_STUDIO_ID), None)
        return [_studio_out(row, default, storage) for row in rows if row.is_active]

    return await _cached("studios", load)


async def list_studios(
    db: AsyncSession, storage: StorageBackend, category: StudioCategory | None = None
) -> list[StudioOut]:
    studios = await _all_studios(db, storage)
    return [s for s in studios if category is None or category in s.categories]


async def get_studio(db: AsyncSession, storage: StorageBackend, studio_id: uuid.UUID) -> StudioOut:
    for studio in await _all_studios(db, storage):
        if studio.id == studio_id:
            return studio
    raise AppError("studio_not_found", "Studio introuvable.", 404)


def _default(models: Sequence[AiModel]) -> AiModel | None:
    """Le modèle proposé d'office : badge « Recommandé », sinon le moins cher."""
    return min(
        models,
        key=lambda model: (model.badge != RECOMMENDED, model.credit_cost, model.sort_order),
        default=None,
    )


async def list_models(db: AsyncSession, kind: ModelKind | None = None) -> list[AiModelOut]:
    """Modèles actifs, du plus cher au moins cher."""

    async def load() -> list[AiModelOut]:
        rows = (
            await db.scalars(
                select(AiModel)
                .where(AiModel.is_active)
                .order_by(AiModel.credit_cost.desc(), AiModel.sort_order)
            )
        ).all()
        defaults = {_default([row for row in rows if row.kind == each]) for each in ModelKind}
        return [
            AiModelOut(
                id=row.id,
                name=row.name,
                provider=row.provider,
                kind=row.kind,
                pricing_unit=row.pricing_unit,
                credits=unit_price(row.credit_cost, PricingUnit(row.pricing_unit)),
                quality=row.quality,
                durations_s=row.durations_s,
                badge=row.badge,
                is_default=row in defaults,
            )
            for row in rows
        ]

    models = await _cached("models", load)
    return [model for model in models if kind is None or model.kind == kind]


async def pick_model(
    db: AsyncSession, kind: ModelKind, model_id: uuid.UUID | None = None
) -> AiModel:
    """Le modèle d'une génération : celui que l'utilisateur a choisi (422 s'il est inactif ou fait
    pour un autre usage), sinon celui proposé d'office."""
    if model_id is not None:
        chosen = await db.get(AiModel, model_id)
        if chosen is None or not chosen.is_active or chosen.kind != kind:
            raise AppError(
                "model_unavailable",
                "Ce modèle d’IA n’est pas disponible ici. Choisissez-en un autre.",
                422,
            )
        return chosen
    rows = await db.scalars(select(AiModel).where(AiModel.kind == kind, AiModel.is_active))
    default = _default(rows.all())
    if default is None:
        raise AppError("model_not_found", "Aucun modèle d’IA n’est disponible.", 503)
    return default


async def cheapest_llm(db: AsyncSession) -> AiModel:
    """Pour les petits textes écrits au passage (fiche d'un talent…), non facturés à part."""
    model = await db.scalar(
        select(AiModel)
        .where(AiModel.kind == ModelKind.LLM, AiModel.is_active)
        .order_by(AiModel.credit_cost, AiModel.sort_order)
        .limit(1)
    )
    if model is None:
        raise AppError("model_not_found", "Aucun modèle de texte n’est disponible.", 503)
    return model


async def llm_of_job(db: AsyncSession, model_id: uuid.UUID | None) -> AiModel:
    """Le modèle de texte choisi au lancement d'un job, même s'il a été désactivé depuis. Un job
    d'avant le choix du modèle n'en a pas : le moins cher."""
    model = await db.get(AiModel, model_id) if model_id else None
    return model or await cheapest_llm(db)


async def list_formats(
    db: AsyncSession,
    storage: StorageBackend,
    channel: FormatChannel,
    category: str | None = None,
) -> list[AdFormatOut]:
    async def load() -> list[AdFormatOut]:
        rows = await db.execute(
            select(AdFormat, Studio.name, Studio.is_active)
            .outerjoin(Studio, Studio.id == AdFormat.studio_id)
            .where(AdFormat.channel == channel.value, AdFormat.is_active)
            .order_by(AdFormat.sort_order, AdFormat.name)
        )
        result = []
        for ad_format, studio_name, studio_active in rows:
            # Un Studio désactivé ne peut plus produire le format : « Bientôt ».
            available = ad_format.studio_id is not None and bool(studio_active)
            result.append(
                AdFormatOut(
                    id=ad_format.id,
                    channel=ad_format.channel,
                    category=ad_format.category,
                    name=ad_format.name,
                    description=ad_format.description,
                    media_kind=ad_format.media_kind,
                    image_url=_url(storage, ad_format.image_key),
                    placements=ad_format.placements,
                    duration_hint=ad_format.duration_hint,
                    studio_id=ad_format.studio_id if available else None,
                    studio_name=studio_name if available else None,
                )
            )
        return result

    formats = await _cached(f"formats:{channel.value}", load)
    return [f for f in formats if category is None or f.category == category]
