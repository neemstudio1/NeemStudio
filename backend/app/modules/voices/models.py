"""Voix : une bibliothèque commune à tous les espaces, séparée des talents.

Remplie par scripts/sync_voices.py depuis la bibliothèque d'ElevenLabs. Une voix se choisit dans
chaque projet (project_voices), rôle par rôle ; aucun talent n'a de voix à lui.
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check
from app.modules.talents.rules import Gender
from app.modules.voices.rules import ACCENT_MAX, NAME_MAX, URL_MAX, VoiceAge, VoiceUse


class Voice(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "voices"
    __table_args__ = (
        enum_check("gender", Gender),
        enum_check("age", VoiceAge),
        enum_check("use", VoiceUse),
        CheckConstraint("cardinality(languages) > 0", name="languages_not_empty"),
        CheckConstraint("popularity >= 0", name="popularity_positive"),
        UniqueConstraint("provider", "provider_voice_id"),
        Index("ix_voices_languages", "languages", postgresql_using="gin"),
        Index("ix_voices_popularity", text("popularity DESC"), postgresql_where=text("is_active")),
    )

    # « Tony - Punchy Ad & Social » : prénom, puis le ton.
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    # Écrite par l'auteur de la voix, le plus souvent en anglais.
    description: Mapped[str] = mapped_column(Text, server_default="")
    # NULL : neutre ou inconnu.
    gender: Mapped[Gender | None] = mapped_column(String(10))
    age: Mapped[VoiceAge | None] = mapped_column(String(15))
    # Codes à deux ou trois lettres (fr, en, wo…). La 1re est la langue d'origine de la voix ;
    # les suivantes, celles où le fournisseur l'a vérifiée.
    languages: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # african, parisian, nigerian… : valeur du fournisseur.
    accent: Mapped[str | None] = mapped_column(String(ACCENT_MAX), index=True)
    use: Mapped[VoiceUse | None] = mapped_column(String(30))
    # Extrait chez le fournisseur : copié dans media (media.voice_id) quand il sert.
    preview_url: Mapped[str] = mapped_column(String(URL_MAX))
    # Caractères générés avec cette voix sur 12 mois, chez le fournisseur : tri « Les plus
    # populaires ».
    popularity: Mapped[int] = mapped_column(BigInteger, server_default="0")
    provider: Mapped[str] = mapped_column(String(40))
    provider_voice_id: Mapped[str] = mapped_column(String(80))
    # Faux : retirée par le fournisseur. Plus proposée ; les projets qui l'ont la gardent.
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
