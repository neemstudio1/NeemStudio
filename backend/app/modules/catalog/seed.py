"""Chargement du catalogue depuis les YAML versionnés de data/ : relançable sans doublon.

Chaque ligne est retrouvée par son id, fixé dans le YAML, puis créée ou mise à jour.
Une ligne retirée du YAML n'est pas supprimée (des projets peuvent y
renvoyer) : elle est désactivée (is_active = false).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import column, or_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.models import AdFormat, AiModel, Studio
from app.modules.catalog.profile import Profile
from app.modules.catalog.rules import (
    DEFAULT_PROFILE_STUDIO_ID,
    FORMAT_CATEGORIES,
    FormatChannel,
    FormatMediaKind,
    ModelKind,
    PricingUnit,
    StudioCategory,
    StudioStep,
)
from app.modules.media.storage import StorageBackend

DATA_DIR = Path(__file__).parent / "data"
IMAGES_DIR = DATA_DIR / "images"
IMAGE_PREFIX = "img"


def image_key(name: str) -> str:
    """Clé du visuel dans le bucket public du catalogue."""
    return f"{IMAGE_PREFIX}/{name}.webp"


def _check_image(name: str | None) -> str | None:
    if name is not None and not (IMAGES_DIR / f"{name}.webp").is_file():
        raise ValueError(f"visuel introuvable : data/images/{name}.webp")
    return name


# ── Lignes des fichiers YAML ─────────────────────────────────────────────────


class StudioEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    name: str = Field(max_length=120)
    description: str
    video_prompt: str | None = Field(default=None, pattern=r"\S")
    script_prompt: str | None = Field(default=None, pattern=r"\S")
    casting_prompt: str | None = Field(default=None, pattern=r"\S")
    references_prompt: str | None = Field(default=None, pattern=r"\S")
    format_code: str | None = Field(default=None, max_length=10)
    image: str | None = None
    categories: list[StudioCategory] = Field(min_length=1)
    steps: list[StudioStep] = Field(min_length=1)
    hot: bool = False
    profile: Profile | None = None

    _image = field_validator("image")(_check_image)

    @field_validator("steps")
    @classmethod
    def _steps_in_order(cls, steps: list[StudioStep]) -> list[StudioStep]:
        order = list(StudioStep)
        positions = [order.index(step) for step in steps]
        if positions != sorted(set(positions)):
            raise ValueError("étapes en double ou dans le désordre")
        return steps


class ModelEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    name: str = Field(max_length=120)
    provider: str = Field(max_length=60)
    provider_ref: str | None = Field(default=None, max_length=200, pattern=r"^[a-z0-9_]+:\S+$")
    kind: ModelKind
    pricing_unit: PricingUnit
    credit_cost: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    durations_s: list[int] | None = Field(default=None, min_length=1)
    badge: str | None = Field(default=None, max_length=20)

    @field_validator("durations_s")
    @classmethod
    def _positive(cls, durations: list[int] | None) -> list[int] | None:
        if durations is not None and any(duration <= 0 for duration in durations):
            raise ValueError("durées positives attendues")
        return durations


class FormatEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    category: str = Field(max_length=40)
    name: str = Field(max_length=120)
    description: str
    media_kind: FormatMediaKind
    image: str | None = None
    studio: uuid.UUID | None = None
    placements: list[str] = Field(default_factory=list)
    duration_hint: str | None = Field(default=None, max_length=20)

    _image = field_validator("image")(_check_image)


class StudiosFile(BaseModel):
    studios: list[StudioEntry]

    @model_validator(mode="after")
    def _check(self) -> "StudiosFile":
        _unique([studio.id for studio in self.studios], "studios")
        if DEFAULT_PROFILE_STUDIO_ID not in {s.id for s in self.studios if s.profile}:
            raise ValueError(
                f"le Studio {DEFAULT_PROFILE_STUDIO_ID} doit exister et avoir un profil"
            )
        return self


class ModelsFile(BaseModel):
    models: list[ModelEntry]

    @model_validator(mode="after")
    def _check(self) -> "ModelsFile":
        _unique([model.id for model in self.models], "modèles")
        return self


class FormatsFile(BaseModel):
    formats: list[FormatEntry]


def _unique(ids: Sequence[uuid.UUID], what: str) -> None:
    duplicates = sorted({str(id_) for id_ in ids if ids.count(id_) > 1})
    if duplicates:
        raise ValueError(f"{what} : id en double {', '.join(duplicates)}")


def _read(name: str) -> Any:
    with (DATA_DIR / name).open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


@dataclass(frozen=True, slots=True)
class Catalog:
    studios: list[StudioEntry]
    models: list[ModelEntry]
    formats: dict[FormatChannel, list[FormatEntry]]


def load_catalog() -> Catalog:
    """Lit et vérifie les YAML ; lève une erreur lisible au moindre problème."""
    studios = StudiosFile.model_validate(_read("studios.yaml")).studios
    models = ModelsFile.model_validate(_read("models.yaml")).models
    formats = {
        FormatChannel.META: FormatsFile.model_validate(_read("formats_meta.yaml")).formats,
        FormatChannel.SOCIAL: FormatsFile.model_validate(_read("social_types.yaml")).formats,
    }
    studio_ids = {studio.id for studio in studios}
    _unique([entry.id for entries in formats.values() for entry in entries], "formats")
    for channel, entries in formats.items():
        for entry in entries:
            if entry.category not in FORMAT_CATEGORIES[channel]:
                raise ValueError(f"format {entry.name} : catégorie inconnue {entry.category}")
            if entry.studio is not None and entry.studio not in studio_ids:
                raise ValueError(f"format {entry.name} : Studio inconnu {entry.studio}")
            if entry.studio is not None and entry.media_kind is not FormatMediaKind.VIDEO:
                raise ValueError(f"format {entry.name} : seul un format vidéo a un Studio")
    return Catalog(studios=studios, models=models, formats=formats)


# ── Écriture en base ─────────────────────────────────────────────────────────


@dataclass(slots=True)
class Counts:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    deactivated: int = 0

    def __str__(self) -> str:
        return (
            f"{self.created} créé(s), {self.updated} mis à jour, {self.unchanged} inchangé(s), "
            f"{self.deactivated} désactivé(s)"
        )


@dataclass(slots=True)
class SeedReport:
    studios: Counts = field(default_factory=Counts)
    models: Counts = field(default_factory=Counts)
    formats: Counts = field(default_factory=Counts)
    images: int = 0


async def _upsert(
    db: AsyncSession,
    table: type[Studio] | type[AiModel] | type[AdFormat],
    rows: list[dict[str, Any]],
) -> tuple[Counts, list[uuid.UUID]]:
    """INSERT … ON CONFLICT (id) DO UPDATE ; renvoie les compteurs et les id écrits.

    Une ligne identique au YAML n'est pas réécrite (son updated_at ne bouge pas).
    """
    counts = Counts()
    for row in rows:
        statement = insert(table).values(**row)
        changed = [name for name in row if name != "id"]
        result = await db.execute(
            statement.on_conflict_do_update(
                index_elements=["id"],
                set_={name: statement.excluded[name] for name in changed},
                where=or_(
                    *(
                        getattr(table, name).is_distinct_from(statement.excluded[name])
                        for name in changed
                    )
                ),
            ).returning(column("xmax").op("=")(0))
        )
        inserted = result.scalar_one_or_none()
        if inserted is None:
            counts.unchanged += 1
            continue
        # xmax = 0 : la ligne vient d'être insérée (et non mise à jour).
        if inserted:
            counts.created += 1
        else:
            counts.updated += 1
    return counts, [row["id"] for row in rows]


async def _deactivate_missing(
    db: AsyncSession,
    table: type[Studio] | type[AiModel] | type[AdFormat],
    keep: list[Any],
    *conditions: Any,
) -> int:
    result = await db.execute(
        update(table)
        .where(table.id.not_in(keep), table.is_active.is_(True), *conditions)
        .values(is_active=False)
        .returning(table.id)
    )
    return len(result.all())


async def seed_catalog(db: AsyncSession, catalog: Catalog | None = None) -> SeedReport:
    """Met la base à l'image des YAML (dans la transaction de `db`)."""
    catalog = catalog or load_catalog()
    report = SeedReport()

    studio_rows = [
        {
            "id": entry.id,
            "name": entry.name,
            "description": entry.description,
            "video_prompt": entry.video_prompt,
            "script_prompt": entry.script_prompt,
            "casting_prompt": entry.casting_prompt,
            "references_prompt": entry.references_prompt,
            "format_code": entry.format_code,
            "image_key": image_key(entry.image) if entry.image else None,
            "categories": [category.value for category in entry.categories],
            "steps": [step.value for step in entry.steps],
            "profile": entry.profile.model_dump(mode="json") if entry.profile else None,
            "is_hot": entry.hot,
            "is_active": True,
            "sort_order": position,
        }
        for position, entry in enumerate(catalog.studios)
    ]
    report.studios, studio_ids = await _upsert(db, Studio, studio_rows)
    report.studios.deactivated = await _deactivate_missing(db, Studio, studio_ids)

    model_rows = [
        {
            **entry.model_dump(exclude={"badge"}),
            "kind": entry.kind.value,
            "pricing_unit": entry.pricing_unit.value,
            "badge": entry.badge,
            "is_active": True,
            "sort_order": position,
        }
        for position, entry in enumerate(catalog.models)
    ]
    report.models, model_ids = await _upsert(db, AiModel, model_rows)
    report.models.deactivated = await _deactivate_missing(db, AiModel, model_ids)

    for channel, entries in catalog.formats.items():
        format_rows = [
            {
                "id": entry.id,
                "channel": channel.value,
                "category": entry.category,
                "name": entry.name,
                "description": entry.description,
                "media_kind": entry.media_kind.value,
                "image_key": image_key(entry.image) if entry.image else None,
                "studio_id": entry.studio,
                "placements": entry.placements,
                "duration_hint": entry.duration_hint,
                "is_active": True,
                "sort_order": position,
            }
            for position, entry in enumerate(entries)
        ]
        counts, format_ids = await _upsert(db, AdFormat, format_rows)
        counts.deactivated = await _deactivate_missing(
            db, AdFormat, format_ids, AdFormat.channel == channel.value
        )
        report.formats.created += counts.created
        report.formats.updated += counts.updated
        report.formats.unchanged += counts.unchanged
        report.formats.deactivated += counts.deactivated

    return report


async def upload_images(storage: StorageBackend) -> int:
    """Envoie les visuels de data/images dans le bucket public (écrase s'ils existent)."""
    paths = sorted(IMAGES_DIR.glob("*.webp"))
    for path in paths:
        await storage.write_public(
            image_key(path.stem), path.read_bytes(), content_type="image/webp"
        )
    return len(paths)
