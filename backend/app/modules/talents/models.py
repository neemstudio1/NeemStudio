"""Talents : des personnages réutilisables (visage, style) d'une pub à l'autre.

Leurs images sont dans media (media.talent_id, media.talent_slot). La voix se choisit à part, dans
chaque projet (module voices).
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check
from app.modules.catalog.rules import array_check_sql
from app.modules.talents.rules import AGE_MAX, AGE_MIN, Gender, TalentTag


class Talent(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "talents"
    __table_args__ = (
        CheckConstraint(f"age BETWEEN {AGE_MIN} AND {AGE_MAX}", name="age_range"),
        CheckConstraint("country ~ '^[A-Z]{2}$'", name="country_iso"),
        enum_check("gender", Gender),
        CheckConstraint(array_check_sql("tags", TalentTag), name="tags"),
    )

    # Espace propriétaire. NULL : talent public NEEM, visible par tous, non modifiable.
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    gender: Mapped[Gender] = mapped_column(String(10))
    age: Mapped[int] = mapped_column(SmallInteger)
    city: Mapped[str] = mapped_column(String(80))
    # Code pays ISO 3166 : CI, SN, NG…
    country: Mapped[str] = mapped_column(String(2))
    role_label: Mapped[str] = mapped_column(String(80))
    style: Mapped[str] = mapped_column(String(200))
    personality: Mapped[str] = mapped_column(String(200))
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # Description physique stable, en anglais, reprise dans le prompt de chaque plan.
    identity_prompt: Mapped[str] = mapped_column(Text)
    # Graine des générations d'images : le même visage d'un plan à l'autre.
    seed: Mapped[int] = mapped_column(Integer)
    # Auteur (uuid de l'utilisateur) : fait historique. NULL pour les talents publics, ou si le
    # compte est supprimé. Les droits viennent du rôle dans l'espace, pas de l'auteur.
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    # Personnage créé depuis une vraie photo : quand le client a confirmé l'accord de la personne.
    consent_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
