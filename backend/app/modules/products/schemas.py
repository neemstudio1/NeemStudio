import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.modules.jobs.schemas import JobOut
from app.modules.products.rules import (
    MAX_ITEMS,
    MAX_PHOTOS,
    ExtractionMethod,
    FailureReason,
    ItemSource,
    ItemStatus,
    PriceStatus,
)

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
ListName = Literal["promise", "ingredients", "benefits", "claims", "objections", "reviews"]


class Item(BaseModel):
    """Une information de la fiche (une ligne Promesse, Allégation, Avis…)."""

    id: uuid.UUID
    text: str
    status: ItemStatus
    # Pourquoi elle est exclue ou à confirmer.
    reason: str | None = None
    source: ItemSource
    decided_by: uuid.UUID | None = None
    decided_at: datetime | None = None


class Photo(BaseModel):
    media_id: uuid.UUID
    # 0 : photo principale, la référence du produit.
    position: int
    url: str | None
    thumbnail_url: str | None


class ProductOut(BaseModel):
    """La fiche. Ni le texte lu, ni la réponse Shopify brute : internes."""

    id: uuid.UUID
    name: str
    brand_name: str | None
    description: str | None
    category: str | None
    audience: str | None
    # Dans l'unité de la devise : 3995 = 39,95 USD ; 25000 = 25 000 XOF.
    price_amount: int | None
    price_currency: str | None
    price_status: PriceStatus
    promise: list[Item]
    ingredients: list[Item]
    benefits: list[Item]
    claims: list[Item]
    objections: list[Item]
    reviews: list[Item]
    photos: list[Photo]
    # Images trouvées sur la page : l'utilisateur coche celles à garder.
    found_images: list[str]
    source_url: str | None
    extraction_method: ExtractionMethod
    failure_reason: FailureReason | None
    failure_message: str | None
    fetched_at: datetime | None
    analysis_job: JobOut | None
    created_at: datetime
    updated_at: datetime


class ProductSummary(BaseModel):
    id: uuid.UUID
    name: str
    brand_name: str | None
    photo_url: str | None
    updated_at: datetime


class ItemIn(BaseModel):
    """Ligne envoyée par l'écran : `id` pour une ligne existante, absent pour une nouvelle."""

    id: uuid.UUID | None = None
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class ProductCreate(BaseModel):
    # Vide au départ : l'analyse du lien ou l'utilisateur le remplira.
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    brand_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = (
        None
    )


class ProductUpdate(BaseModel):
    """Seuls les champs envoyés changent. Changer le prix le remet « à confirmer », sauf si
    price_status est envoyé avec."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    brand_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = (
        None
    )
    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)] | None
    ) = None
    category: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = None
    audience: Text | None = None
    price_amount: int | None = Field(default=None, ge=0, le=10**15)
    price_currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    price_status: PriceStatus | None = None
    # Une liste envoyée remplace la liste entière (ordre compris).
    lists: dict[ListName, Annotated[list[ItemIn], Field(max_length=MAX_ITEMS)]] | None = None

    @model_validator(mode="after")
    def _price_pair(self) -> Self:
        sent = self.model_fields_set
        if ("price_amount" in sent) != ("price_currency" in sent):
            raise ValueError("price_amount et price_currency vont ensemble")
        if (self.price_amount is None) != (self.price_currency is None):
            raise ValueError("prix et devise : tous deux renseignés, ou tous deux vides")
        return self


class AnalyzeIn(BaseModel):
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]
    # « Relancer l'analyse » : relit la page même si elle a été lue il y a moins de 24 h.
    force: bool = False
    # Modèle de texte choisi ; absent : celui proposé d'office.
    model_id: uuid.UUID | None = None
    # Projet d'où part l'analyse : son étape Produit retient le modèle choisi.
    project_id: uuid.UUID | None = None


class PhotosIn(BaseModel):
    """Photos gardées, dans l'ordre : la première est la principale."""

    media_ids: list[uuid.UUID] = Field(max_length=MAX_PHOTOS)


class ImportIn(BaseModel):
    """Images trouvées sur la page que l'utilisateur a cochées."""

    urls: list[str] = Field(min_length=1, max_length=MAX_PHOTOS)
