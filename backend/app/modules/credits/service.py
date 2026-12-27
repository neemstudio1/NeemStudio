"""Crédits : réserver au lancement, débiter au succès, rendre à l'échec.

Chaque mouvement verrouille la ligne credit_accounts de l'espace, puis écrit une ligne dans le
journal et met le compte à jour dans la même transaction : le solde est toujours la somme du
journal. Le journal ne se modifie jamais (déclencheur en base).
"""

import uuid
from collections.abc import Sequence

import structlog
from sqlalchemy import Text, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.models import Workspace
from app.modules.catalog.models import AiModel
from app.modules.catalog.rules import ModelKind, PricingUnit, VideoQuality
from app.modules.credits.models import CreditAccount, CreditLedger
from app.modules.credits.rules import (
    ENTRY_LABEL,
    VISIBLE,
    CreditEntryType,
    fmt,
    price,
    unit_price,
)
from app.modules.credits.schemas import (
    BalanceOut,
    EstimatedItem,
    EstimateItem,
    EstimateOut,
    LedgerLine,
    LedgerPage,
)
from app.modules.jobs.models import Job
from app.modules.projects.models import Project

logger = structlog.get_logger("app.credits")

PAGE_SIZE = 20
REASON_MAX = 200


def generation_reason(what: str, project: str | None = None) -> str:
    """« Génération — 6 plans vidéo (Sérum Éclat) »."""
    text = f"{ENTRY_LABEL[CreditEntryType.CAPTURE]} — {what}"
    if project:
        text += f" ({project})"
    return text[:REASON_MAX]


def insufficient(needed: int, available: int) -> AppError:
    missing = needed - available
    return AppError(
        "insufficient_credits",
        f"Crédits insuffisants : il en faut {fmt(needed)}, il en reste {fmt(available)}.",
        402,
        details={"needed": needed, "available": available, "missing": missing},
    )


# ── Compte ───────────────────────────────────────────────────────────────────


async def open_account(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    """Compte à 0 d'un nouvel espace."""
    await db.execute(
        insert(CreditAccount).values(workspace_id=workspace_id).on_conflict_do_nothing()
    )


async def _lock(db: AsyncSession, workspace_id: uuid.UUID) -> CreditAccount:
    """Le compte de l'espace, verrouillé jusqu'à la fin de la transaction."""
    await open_account(db, workspace_id)
    return (
        await db.scalars(
            select(CreditAccount)
            .where(CreditAccount.workspace_id == workspace_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).one()


def _write(
    db: AsyncSession,
    account: CreditAccount,
    entry_type: CreditEntryType,
    *,
    delta_balance: int = 0,
    delta_reserved: int = 0,
    reason: str,
    job: Job | None = None,
    job_run: int | None = None,
    batch_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
) -> CreditLedger:
    account.balance += delta_balance
    account.reserved += delta_reserved
    line = CreditLedger(
        workspace_id=account.workspace_id,
        entry_type=entry_type,
        delta_balance=delta_balance,
        delta_reserved=delta_reserved,
        balance_after=account.balance,
        reserved_after=account.reserved,
        job_id=job.id if job else None,
        job_run=job_run,
        batch_id=batch_id,
        reason=reason[:REASON_MAX],
        created_by=created_by,
    )
    db.add(line)
    return line


async def get_balance(db: AsyncSession, workspace_id: uuid.UUID) -> BalanceOut:
    account = await db.get(CreditAccount, workspace_id, populate_existing=True)
    return BalanceOut.of(account)


async def give_welcome(db: AsyncSession, workspace_id: uuid.UUID, amount: int) -> None:
    """Crédits de bienvenue : une seule fois par espace (index unique)."""
    if amount <= 0:
        return
    account = await _lock(db, workspace_id)
    _write(
        db,
        account,
        CreditEntryType.WELCOME,
        delta_balance=amount,
        reason=ENTRY_LABEL[CreditEntryType.WELCOME],
    )
    await db.flush()


async def grant(
    db: AsyncSession, workspace_id: uuid.UUID, amount: int, reason: str, by: uuid.UUID
) -> BalanceOut:
    """Crédits offerts par un administrateur NEEM."""
    if await db.get(Workspace, workspace_id) is None:
        raise AppError("workspace_not_found", "Espace introuvable.", 404)
    account = await _lock(db, workspace_id)
    _write(db, account, CreditEntryType.GRANT, delta_balance=amount, reason=reason, created_by=by)
    await db.flush()
    logger.info("credits_granted", workspace_id=str(workspace_id), amount=str(amount), by=str(by))
    return BalanceOut.of(account)


# ── Jobs ─────────────────────────────────────────────────────────────────────


async def reserve(db: AsyncSession, job: Job, reason: str) -> None:
    """Met de côté le coût estimé du job, ou refuse (402) si le solde ne suffit pas."""
    await reserve_batch(db, [job], reason)


async def reserve_batch(db: AsyncSession, jobs: Sequence[Job], reason: str) -> None:
    """Tout ou rien : les jobs lancés ensemble sont tous réservés, ou aucun."""
    paying = [job for job in jobs if job.credits_estimated > 0]
    if not paying:
        return
    workspaces = {job.workspace_id for job in paying}
    if len(workspaces) != 1:
        raise ValueError("reserve_batch : des jobs de plusieurs espaces")
    total = sum(job.credits_estimated for job in paying)
    account = await _lock(db, workspaces.pop())
    if total > account.available:
        raise insufficient(total, account.available)
    batch_id = uuid.uuid4() if len(paying) > 1 else None
    for job in paying:
        last = await db.scalar(
            select(func.max(CreditLedger.job_run)).where(
                CreditLedger.job_id == job.id, CreditLedger.entry_type == CreditEntryType.RESERVE
            )
        )
        _write(
            db,
            account,
            CreditEntryType.RESERVE,
            delta_reserved=job.credits_estimated,
            reason=reason,
            job=job,
            job_run=(last or 0) + 1,
            batch_id=batch_id,
        )
    await db.flush()


async def capture(db: AsyncSession, job: Job) -> None:
    """Job réussi : la réservation est débitée. Sans effet la deuxième fois."""
    await _settle(db, job, CreditEntryType.CAPTURE)


async def release(db: AsyncSession, job: Job) -> None:
    """Job échoué ou annulé : la réservation est rendue, le client ne paie rien."""
    await _settle(db, job, CreditEntryType.RELEASE)


async def _open_reservation(db: AsyncSession, job_id: uuid.UUID) -> CreditLedger | None:
    """Réservation du dernier essai, si elle n'a été ni débitée ni rendue."""
    reservation = await db.scalar(
        select(CreditLedger)
        .where(CreditLedger.job_id == job_id, CreditLedger.entry_type == CreditEntryType.RESERVE)
        .order_by(CreditLedger.job_run.desc())
        .limit(1)
    )
    if reservation is None:
        return None
    done = await db.scalar(
        select(CreditLedger.id)
        .where(
            CreditLedger.job_id == job_id,
            CreditLedger.job_run == reservation.job_run,
            CreditLedger.entry_type.in_((CreditEntryType.CAPTURE, CreditEntryType.RELEASE)),
        )
        .limit(1)
    )
    return None if done else reservation


async def _settle(db: AsyncSession, job: Job, entry_type: CreditEntryType) -> None:
    if await _open_reservation(db, job.id) is None:
        return  # rien de réservé (job gratuit), ou déjà réglé
    account = await _lock(db, job.workspace_id)
    # Relu sous le verrou : deux appels simultanés ne règlent qu'une fois.
    reservation = await _open_reservation(db, job.id)
    if reservation is None:
        return
    amount = reservation.delta_reserved
    _write(
        db,
        account,
        entry_type,
        delta_balance=-amount if entry_type is CreditEntryType.CAPTURE else 0,
        delta_reserved=-amount,
        reason=reservation.reason,
        job=job,
        job_run=reservation.job_run,
        batch_id=reservation.batch_id,
    )
    if entry_type is CreditEntryType.CAPTURE:
        job.credits_charged += amount
    await db.flush()


async def first_reason(db: AsyncSession, job_id: uuid.UUID) -> str | None:
    reason: str | None = await db.scalar(
        select(CreditLedger.reason)
        .where(CreditLedger.job_id == job_id, CreditLedger.entry_type == CreditEntryType.RESERVE)
        .order_by(CreditLedger.job_run)
        .limit(1)
    )
    return reason


# ── Historique ───────────────────────────────────────────────────────────────


async def list_ledger(db: AsyncSession, workspace_id: uuid.UUID, page: int) -> LedgerPage:
    """Ce qui a changé le solde, du plus récent au plus ancien. Les jobs lancés ensemble ne
    font qu'une ligne ; les réservations rendues n'apparaissent pas."""
    key = func.coalesce(CreditLedger.batch_id, CreditLedger.id)
    created_at = func.max(CreditLedger.created_at)
    query = (
        select(
            key.label("id"),
            created_at.label("created_at"),
            CreditLedger.entry_type,
            func.min(CreditLedger.reason).label("reason"),
            func.sum(CreditLedger.delta_balance).label("amount"),
            func.count(func.distinct(CreditLedger.job_id)).label("jobs"),
            # min() : PostgreSQL n'agrège pas les uuid, d'où le passage par le texte.
            func.min(cast(Project.id, Text)).label("project_id"),
            func.min(Project.name).label("project_name"),
            func.min(cast(CreditLedger.batch_id, Text)).label("batch_id"),
        )
        .outerjoin(Job, Job.id == CreditLedger.job_id)
        .outerjoin(Project, Project.id == Job.project_id)
        .where(CreditLedger.workspace_id == workspace_id, CreditLedger.entry_type.in_(VISIBLE))
        .group_by(key, CreditLedger.entry_type)
        .order_by(created_at.desc(), key)
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE + 1)
    )
    rows = (await db.execute(query)).all()
    batches = [uuid.UUID(row.batch_id) for row in rows if row.batch_id]
    launched: dict[uuid.UUID, int] = {}
    if batches:
        counts = await db.execute(
            select(CreditLedger.batch_id, func.count(func.distinct(CreditLedger.job_id)))
            .where(
                CreditLedger.batch_id.in_(batches),
                CreditLedger.entry_type == CreditEntryType.RESERVE,
            )
            .group_by(CreditLedger.batch_id)
        )
        launched = {batch: count for batch, count in counts if batch}
    items = [
        LedgerLine(
            id=row.id,
            created_at=row.created_at,
            entry_type=row.entry_type,
            reason=row.reason,
            project_id=uuid.UUID(row.project_id) if row.project_id else None,
            project_name=row.project_name,
            amount=row.amount,
            jobs=row.jobs,
            jobs_launched=launched.get(uuid.UUID(row.batch_id), row.jobs)
            if row.batch_id
            else row.jobs,
        )
        for row in rows[:PAGE_SIZE]
    ]
    return LedgerPage(items=items, page=page, has_more=len(rows) > PAGE_SIZE)


# ── Estimation ───────────────────────────────────────────────────────────────


def estimate(model: AiModel, item: EstimateItem) -> int:
    """Prix d'une demande, en crédits entiers. Vidéo : coût x durée ; image, texte : à l'unité.
    `count` demandes identiques sont autant de jobs : chacun est arrondi puis débité à part."""
    unit = PricingUnit(model.pricing_unit)
    quantity = {
        PricingUnit.PER_SECOND: item.duration_s or (model.durations_s or [5])[0],
        PricingUnit.PER_IMAGE: 1,
        PricingUnit.PER_CALL: 1,
        PricingUnit.PER_1000_CHARS: item.chars or 0,
        PricingUnit.PER_1000_TOKENS: item.tokens or 0,
    }[unit]
    return price(model.credit_cost, unit, quantity) * item.count


def cost_of(model: AiModel) -> int:
    """Prix d'une génération facturée à l'image ou à l'appel : celui affiché sur le bouton."""
    return unit_price(model.credit_cost, PricingUnit(model.pricing_unit))


async def video_costs(db: AsyncSession, duration_s: int) -> dict[VideoQuality, int]:
    """Prix d'une vidéo de cette durée dans chaque qualité proposée, avec le modèle actif le moins
    cher. Une qualité sans modèle actif est absente."""
    rows = await db.execute(
        select(AiModel.quality, func.min(AiModel.credit_cost))
        .where(
            AiModel.kind == ModelKind.VIDEO_REF,
            AiModel.pricing_unit == PricingUnit.PER_SECOND,
            AiModel.is_active,
            AiModel.quality.is_not(None),
        )
        .group_by(AiModel.quality)
    )
    cheapest = {VideoQuality(quality): cost for quality, cost in rows if quality}
    return {
        quality: price(cheapest[quality], PricingUnit.PER_SECOND, duration_s)
        for quality in VideoQuality
        if quality in cheapest
    }


async def estimate_items(db: AsyncSession, items: Sequence[EstimateItem]) -> EstimateOut:
    ids = {item.model_id for item in items}
    models = {
        model.id: model
        for model in await db.scalars(
            select(AiModel).where(AiModel.id.in_(ids), AiModel.is_active.is_(True))
        )
    }
    if len(models) != len(ids):
        raise AppError("model_not_found", "Modèle introuvable.", 404)
    priced = [
        EstimatedItem(model_id=item.model_id, credits=estimate(models[item.model_id], item))
        for item in items
    ]
    return EstimateOut(total=sum(p.credits for p in priced), items=priced)
