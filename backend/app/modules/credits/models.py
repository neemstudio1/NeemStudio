"""Crédits d'un espace : un compte (solde courant) et un journal qu'on ne modifie jamais."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPrimaryKey, enum_check
from app.modules.credits.rules import AMOUNTS_SQL, JOB_SQL, CreditEntryType

Amount = Numeric(12, 2)


class CreditAccount(Base):
    """Une ligne par espace. Verrouillée (FOR UPDATE) à chaque mouvement : deux lancements
    simultanés ne peuvent pas dépenser les mêmes crédits."""

    __tablename__ = "credit_accounts"
    __table_args__ = (
        CheckConstraint("reserved >= 0", name="reserved_positive"),
        CheckConstraint("balance - reserved >= 0", name="available_positive"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    # Crédits de l'espace, réservations comprises. Égal à la somme du journal.
    balance: Mapped[Decimal] = mapped_column(Amount, server_default=text("0"))
    # Mis de côté par les jobs en cours.
    reserved: Mapped[Decimal] = mapped_column(Amount, server_default=text("0"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @property
    def available(self) -> Decimal:
        """Ce que le client peut encore dépenser : le solde affiché."""
        return self.balance - self.reserved


class CreditLedger(UUIDPrimaryKey, Base):
    """Journal des mouvements. Un déclencheur refuse UPDATE et DELETE (migration 0008) ; seule
    la suppression de l'espace emporte ses lignes."""

    __tablename__ = "credit_ledger"
    __table_args__ = (
        enum_check("entry_type", CreditEntryType),
        CheckConstraint(AMOUNTS_SQL, name="amounts"),
        CheckConstraint(JOB_SQL, name="job"),
        CheckConstraint("job_run IS NULL OR job_run > 0", name="job_run_positive"),
        # Une seule réservation, un seul débit, un seul remboursement par essai d'un job :
        # un webhook reçu deux fois ne débite pas deux fois.
        UniqueConstraint("job_id", "job_run", "entry_type"),
        # Les crédits de bienvenue ne se donnent qu'une fois.
        Index(
            "uq_credit_ledger_welcome",
            "workspace_id",
            unique=True,
            postgresql_where=text("entry_type = 'welcome'"),
        ),
        Index("ix_credit_ledger_workspace_id_created_at", "workspace_id", "created_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    entry_type: Mapped[CreditEntryType] = mapped_column(String(20))
    delta_balance: Mapped[Decimal] = mapped_column(Amount)
    delta_reserved: Mapped[Decimal] = mapped_column(Amount)
    # État du compte juste après ce mouvement.
    balance_after: Mapped[Decimal] = mapped_column(Amount)
    reserved_after: Mapped[Decimal] = mapped_column(Amount)
    # CASCADE, mais le déclencheur refuse de supprimer un job seul : il part avec son espace.
    # Pas d'index à part : l'unicité (job_id, job_run, entry_type) en sert.
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    # Essai du job : 1 au lancement, 2 après « Relancer »…
    job_run: Mapped[int | None] = mapped_column(SmallInteger)
    # Commun aux jobs lancés ensemble : une seule ligne dans l'historique.
    batch_id: Mapped[uuid.UUID | None] = mapped_column()
    # Libellé lisible : « Génération — 6 plans vidéo (Sérum Éclat) ».
    reason: Mapped[str] = mapped_column(String(200))
    # Administrateur NEEM qui a offert des crédits ; vide pour tout le reste.
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # clock_timestamp() : les lignes d'une même transaction restent dans l'ordre.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
