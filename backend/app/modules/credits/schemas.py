import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.modules.credits.models import CreditAccount
from app.modules.credits.rules import CreditEntryType


class BalanceOut(BaseModel):
    """`available` est le solde affiché au client ; `reserved`, ce que ses jobs en cours ont mis
    de côté."""

    balance: int
    reserved: int
    available: int

    @classmethod
    def of(cls, account: CreditAccount | None) -> "BalanceOut":
        if account is None:
            return cls(balance=0, reserved=0, available=0)
        return cls(balance=account.balance, reserved=account.reserved, available=account.available)


class LedgerLine(BaseModel):
    """Une ligne de l'historique : un mouvement, ou les jobs lancés ensemble."""

    id: uuid.UUID
    created_at: datetime
    entry_type: CreditEntryType
    reason: str
    project_id: uuid.UUID | None
    project_name: str | None
    # Négatif pour une génération.
    amount: int
    # Jobs débités dans cette ligne, sur combien lancés ensemble (0 hors génération).
    jobs: int
    jobs_launched: int


class LedgerPage(BaseModel):
    items: list[LedgerLine]
    page: int
    has_more: bool


class EstimateItem(BaseModel):
    model_id: uuid.UUID
    # Vidéo : durée d'un plan (par défaut, la première durée proposée par le modèle).
    duration_s: int | None = Field(default=None, ge=1, le=120)
    # Images, ou plans identiques.
    count: int = Field(default=1, ge=1, le=100)
    # Voix : longueur du texte. Texte : jetons.
    chars: int | None = Field(default=None, ge=1, le=1_000_000)
    tokens: int | None = Field(default=None, ge=1, le=10_000_000)


class EstimateIn(BaseModel):
    items: list[EstimateItem] = Field(min_length=1, max_length=200)


class EstimatedItem(BaseModel):
    model_id: uuid.UUID
    credits: int


class EstimateOut(BaseModel):
    total: int
    items: list[EstimatedItem]


class GrantIn(BaseModel):
    workspace_id: uuid.UUID
    amount: int = Field(gt=0, le=1_000_000)
    reason: str = Field(min_length=1, max_length=200)
