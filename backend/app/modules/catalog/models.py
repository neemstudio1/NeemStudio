"""Catalogue : tables globales (sans workspace_id), partagées par tous les clients.

Remplies par scripts/seed_catalog.py depuis app/modules/catalog/data/*.yaml. L'id de chaque
ligne est fixé dans le YAML : c'est la clé du seed et celle des URL.
"""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check
from app.modules.catalog.rules import (
    FormatChannel,
    FormatMediaKind,
    ModelKind,
    PricingUnit,
    StudioCategory,
    StudioStep,
    VideoQuality,
    array_check_sql,
)


class Studio(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "studios"
    __table_args__ = (
        CheckConstraint(array_check_sql("categories", StudioCategory), name="categories"),
        CheckConstraint(array_check_sql("steps", StudioStep), name="steps"),
        CheckConstraint("cardinality(steps) > 0", name="steps_not_empty"),
    )

    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    # Notre prompt qui guide l'IA vidéo pour ce type de vidéo. NULL : pas encore rédigé.
    # Interne : jamais renvoyé par l'API.
    video_prompt: Mapped[str | None] = mapped_column(Text)
    # Notre prompt qui guide l'IA qui écrit le script de ce Studio : ton, structure du récit, qui
    # parle. Ajouté aux règles communes (creative/prompts/_regles.md). Interne, jamais montré au
    # client. NULL : pas encore rédigé, seules les règles communes s'appliquent.
    script_prompt: Mapped[str | None] = mapped_column(Text)
    # Étape Casting : consignes pour créer un talent dans ce Studio (fiche, portrait, plans).
    # Ajoutées aux règles communes (talents/prompts/_creation.md). Interne. NULL : aucune.
    casting_prompt: Mapped[str | None] = mapped_column(Text)
    # Étape Références : consignes pour les images de référence (packshot, talent avec le
    # produit, décors). Ajoutées aux règles communes (casting/prompts/_references.md). Interne.
    references_prompt: Mapped[str | None] = mapped_column(Text)
    # Format étudié du référentiel Creative Strategist (F20, F03…).
    format_code: Mapped[str | None] = mapped_column(String(10))
    image_key: Mapped[str | None] = mapped_column(String(512))
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # Étapes brutes ; les étapes d'un projet sont calculées par rules.effective_steps().
    steps: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # NULL : hérite du profil du Studio UGC. Forme : voir profile.Profile.
    profile: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    is_hot: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class AiModel(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "ai_models"
    __table_args__ = (
        enum_check("kind", ModelKind),
        enum_check("pricing_unit", PricingUnit),
        enum_check("quality", VideoQuality),
        CheckConstraint("credit_cost >= 0", name="credit_cost_positive"),
        CheckConstraint(
            "durations_s IS NULL OR (cardinality(durations_s) > 0 AND 0 < ALL(durations_s))",
            name="durations_positive",
        ),
    )

    name: Mapped[str] = mapped_column(String(120))
    provider: Mapped[str] = mapped_column(String(60))
    # « <agrégateur>:<modèle chez lui> », lu par la passerelle IA. NULL : relié à aucun
    # agrégateur, donc disponible en mode factice seulement. `provider` n'est
    # que la marque affichée au client.
    provider_ref: Mapped[str | None] = mapped_column(String(200))
    kind: Mapped[ModelKind] = mapped_column(String(10))
    pricing_unit: Mapped[PricingUnit] = mapped_column(String(20))
    # Vidéo seulement : une ligne par qualité, chacune avec son prix.
    quality: Mapped[VideoQuality | None] = mapped_column(String(5))
    # Taux interne, en crédits par unité, calculé par le seed. Le client ne voit que des crédits
    # entiers : credits.rules.price().
    credit_cost: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    durations_s: Mapped[list[int] | None] = mapped_column(ARRAY(Integer))
    badge: Mapped[str | None] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class AdFormat(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "ad_formats"
    __table_args__ = (
        enum_check("channel", FormatChannel),
        enum_check("media_kind", FormatMediaKind),
    )

    channel: Mapped[FormatChannel] = mapped_column(String(10))
    category: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    media_kind: Mapped[FormatMediaKind] = mapped_column(String(10))
    image_key: Mapped[str | None] = mapped_column(String(512))
    # Studio qui produit ce format ; NULL : « Bientôt » (formats image / carrousel, remix).
    studio_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("studios.id", ondelete="SET NULL"), index=True
    )
    placements: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    # Durée conseillée, en texte (« 10-20 s ») : types TikTok & Reels.
    duration_hint: Mapped[str | None] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))
