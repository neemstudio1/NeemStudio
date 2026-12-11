from fastapi import APIRouter

from app.core.db import DbSession
from app.modules.accounts import service
from app.modules.accounts.dependencies import Account
from app.modules.accounts.schemas import MeResponse, MeUpdate

router = APIRouter(tags=["accounts"])


@router.get("/me")
async def read_me(user: Account, db: DbSession) -> MeResponse:
    return await service.read_me(db, user)


@router.patch("/me")
async def update_me(payload: MeUpdate, user: Account, db: DbSession) -> MeResponse:
    await service.update_me(db, user, payload)
    return await service.read_me(db, user)
