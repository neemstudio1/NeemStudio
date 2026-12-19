"""Accès à PostgreSQL : moteur async, sessions, base déclarative et mixins communs."""

import importlib
import pkgutil
import uuid
from collections.abc import AsyncIterator, Iterable
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from fastapi import Depends
from sqlalchemy import CheckConstraint, DateTime, MetaData, func, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.config import get_settings

# Noms de contraintes stables, pour des migrations Alembic reproductibles.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    # Relit les valeurs calculées par la base (id, created_at, updated_at) après INSERT et UPDATE :
    # en async, un attribut expiré ne peut pas être rechargé paresseusement.
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012


class UUIDPrimaryKey:
    """Clé primaire UUID générée par PostgreSQL (gen_random_uuid())."""

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()"), sort_order=-100
    )


class Timestamps:
    """created_at / updated_at en timestamptz, renseignés par la base (UTC)."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), sort_order=100
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), sort_order=101
    )


def enum_check(column: str, enum: Iterable[StrEnum]) -> CheckConstraint:
    """Contrainte CHECK « colonne IN (valeurs de l'énumération) », nommée ck_<table>_<colonne>."""
    values = ", ".join(f"'{member.value}'" for member in enum)
    return CheckConstraint(f"{column} IN ({values})", name=column)


def import_all_models() -> None:
    """Importe app/modules/*/models.py pour enregistrer toutes les tables dans Base.metadata."""
    import app.modules

    for module in pkgutil.iter_modules(app.modules.__path__):
        if module.ispkg:
            try:
                importlib.import_module(f"app.modules.{module.name}.models")
            except ModuleNotFoundError as exc:
                if exc.name != f"app.modules.{module.name}.models":
                    raise


# Le moteur ne se connecte qu'à la première requête : l'import reste sans effet de bord.
engine = create_async_engine(get_settings().DATABASE_URL, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """Une session et une transaction par requête : commit si tout va bien, sinon rollback."""
    async with SessionLocal() as session, session.begin():
        yield session


# scope="function" : le commit a lieu AVANT l'envoi de la réponse. Avec la portée par défaut,
# FastAPI fermerait la dépendance après la réponse et un commit en échec renverrait quand même 200.
DbSession = Annotated[AsyncSession, Depends(get_db, scope="function")]
