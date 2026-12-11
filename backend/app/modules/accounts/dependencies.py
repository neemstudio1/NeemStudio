from typing import Annotated

from fastapi import Depends

from app.core.db import DbSession
from app.core.security import AuthenticatedUser
from app.modules.accounts.models import User
from app.modules.accounts.service import get_or_create_user


async def get_account(current: AuthenticatedUser, db: DbSession) -> User:
    """Utilisateur courant en base, créé à son premier appel."""
    return await get_or_create_user(db, current)


Account = Annotated[User, Depends(get_account)]
