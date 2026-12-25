"""Talents : des personnages réutilisables (visage, style, voix) d'une pub à l'autre.

Leurs images et l'extrait de leur voix sont dans media (media.talent_id, media.talent_slot).
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.modules.catalog.rules import array_check_sql
from app.modules.talents.rules import AGE_MAX, AGE_MIN, TalentTag


class Talent(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "talents"
    __table_args__ = (
        CheckConstraint(f"age BETWEEN {AGE_MIN} AND {AGE_MAX}", name="age_range"),
        CheckConstraint("country ~ '^[A-Z]{2}$'", name="country_iso"),
        CheckConstraint("cardinality(languages) > 0", name="languages_not_empty"),
        CheckConstraint(array_check_sql("tags", TalentTag), name="tags"),
    )

    # Espace propriétaire. NULL : talent public NEEM, visible par tous, non modifiable.
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    age: Mapped[int] = mapped_column(SmallInteger)
    city: Mapped[str] = mapped_column(String(80))
    # Code pays ISO 3166 : CI, SN, NG…
    country: Mapped[str] = mapped_column(String(2))
    role_label: Mapped[str] = mapped_column(String(80))
    style: Mapped[str] = mapped_column(String(200))
    personality: Mapped[str] = mapped_column(String(200))
    # Langues parlées, telles qu'affichées : FR, Nouchi, Wolof…
    languages: Mapped[list[str]] = mapped_column(ARRAY(Text))
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # Description physique stable, en anglais, reprise dans le prompt de chaque plan.
    identity_prompt: Mapped[str] = mapped_column(Text)
    # Graine des générations d'images : le même visage d'un plan à l'autre.
    seed: Mapped[int] = mapped_column(Integer)
    # Voix chez le fournisseur (aggregators/<voice_provider>.yaml) et son libellé à l'écran.
    voice_provider: Mapped[str | None] = mapped_column(String(40))
    voice_id: Mapped[str | None] = mapped_column(String(80))
    voice_label: Mapped[str | None] = mapped_column(String(60))
    # Auteur (uuid de l'utilisateur) : fait historique. NULL pour les talents publics, ou si le
    # compte est supprimé. Les droits viennent du rôle dans l'espace, pas de l'auteur.
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
