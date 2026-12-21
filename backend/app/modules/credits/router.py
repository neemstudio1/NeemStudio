"""Routes /api/credits (espace actif) et /api/admin/credits (administrateurs NEEM)."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from app.core.db import DbSession
from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.accounts.dependencies import Account
from app.modules.credits import service
from app.modules.credits.schemas import BalanceOut, EstimateIn, EstimateOut, GrantIn, LedgerPage
from app.modules.jobs import events

router = APIRouter(tags=["credits"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]


@router.get("/credits/balance")
async def get_balance(ctx: Reader, db: DbSession) -> BalanceOut:
    """Solde de l'espace actif. Le direct envoie credits.updated quand il change hors d'un job ;
    après un événement job.*, relire cette route."""
    return await service.get_balance(db, ctx.workspace.id)


@router.get("/credits/ledger")
async def list_ledger(
    ctx: Reader, db: DbSession, page: Annotated[int, Query(ge=1, le=10_000)] = 1
) -> LedgerPage:
    """Historique lisible : date, opération, projet, montant."""
    return await service.list_ledger(db, ctx.workspace.id, page)


@router.post("/credits/estimate")
async def estimate(body: EstimateIn, _: Reader, db: DbSession) -> EstimateOut:
    """Coût, en crédits, d'une liste de générations. Ne réserve rien."""
    return await service.estimate_items(db, body.items)


@router.post("/admin/credits/grant")
async def grant(
    body: GrantIn, user: Account, db: DbSession, background: BackgroundTasks
) -> BalanceOut:
    """Offre des crédits à un espace. Réservé aux administrateurs NEEM."""
    if not user.is_platform_admin:
        raise AppError("forbidden", "Action réservée à l'équipe NEEM.", 403)
    balance = await service.grant(db, body.workspace_id, body.amount, body.reason, user.id)
    background.add_task(events.send, body.workspace_id, events.CREDITS_UPDATED, balance)
    return balance
