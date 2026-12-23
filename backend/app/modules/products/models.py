"""Produits : la fiche (avec la dernière lecture de son lien) et ses photos."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey, enum_check
from app.modules.products.rules import (
    MAX_PHOTOS,
    PAGE_TEXT_MAX,
    ExtractionMethod,
    FailureReason,
    PriceStatus,
)


class Product(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "products"
    __table_args__ = (
        enum_check("price_status", PriceStatus),
        enum_check("extraction_method", ExtractionMethod),
        enum_check("failure_reason", FailureReason),
        CheckConstraint("(price_amount IS NULL) = (price_currency IS NULL)", name="price_pair"),
        CheckConstraint("price_amount >= 0", name="price_positive"),
        CheckConstraint("price_currency ~ '^[A-Z]{3}$'", name="price_currency_iso"),
        CheckConstraint(f"char_length(page_text) <= {PAGE_TEXT_MAX}", name="page_text_max"),
        # Liste « Choisir un produit existant » ; sert aussi d'index à workspace_id.
        Index("ix_products_workspace_id_updated_at", "workspace_id", "updated_at"),
        # Même lien lu récemment dans l'espace : on reprend le texte.
        Index("ix_products_workspace_id_source_url", "workspace_id", "source_url", "fetched_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    brand_name: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(60))
    # Public suggéré par la page ; la cible de la vidéo se règle sur le projet.
    audience: Mapped[str | None] = mapped_column(String(300))
    # Dans l'unité de la devise : 3995 = 39,95 USD ; 25000 = 25 000 XOF.
    price_amount: Mapped[int | None] = mapped_column(BigInteger)
    price_currency: Mapped[str | None] = mapped_column(String(3))
    price_status: Mapped[PriceStatus] = mapped_column(
        String(12), server_default=PriceStatus.TO_CONFIRM.value
    )
    # Listes de la fiche (promesses, ingrédients, bénéfices, allégations, objections, avis) :
    # {"claims": [{"id", "text", "status", "reason", "source"}], …}. Voir schemas.Item.
    analysis: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))

    # Dernière lecture du lien.
    source_url: Mapped[str | None] = mapped_column(String(2048))
    extraction_method: Mapped[ExtractionMethod] = mapped_column(
        String(10), server_default=ExtractionMethod.MANUAL.value
    )
    # Texte nettoyé de la page. Interne : jamais renvoyé au client.
    page_text: Mapped[str | None] = mapped_column(Text)
    # Réponse Shopify brute ; NULL pour les autres sites.
    raw_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # Adresses des images trouvées sur la page, avant le choix de l'utilisateur.
    found_images: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    failure_reason: Mapped[FailureReason | None] = mapped_column(String(20))
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Analyse en cours ou dernière analyse, suivie en direct.
    # use_alter : projects → products → jobs → projects forme une boucle ; cette clé se pose à part.
    analysis_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL", use_alter=True), index=True
    )

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductMedia(Base):
    """Association Product — Media : les photos gardées, la position 0 est la principale.

    Pas de workspace_id : toujours lue via son produit, lui-même filtré par l'espace.
    """

    __tablename__ = "product_media"
    __table_args__ = (
        CheckConstraint(f"position BETWEEN 0 AND {MAX_PHOTOS - 1}", name="position_range"),
        # Une photo appartient à un seul produit.
        UniqueConstraint("media_id"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    media_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media.id", ondelete="CASCADE"))
