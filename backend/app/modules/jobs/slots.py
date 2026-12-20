"""Places limitées, partagées par tous les workers (verrou Redis)."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from redis.asyncio import Redis
from redis.asyncio.client import Pipeline
from redis.exceptions import WatchError

# Place rendue seule si le worker meurt sans la libérer.
TTL_S = 60


@dataclass(frozen=True, slots=True)
class Slot:
    key: str
    token: str

    async def renew(self, redis: Redis) -> None:
        await self._if_mine(redis, lambda pipe: pipe.expire(self.key, TTL_S))

    async def release(self, redis: Redis) -> None:
        await self._if_mine(redis, lambda pipe: pipe.delete(self.key))

    async def _if_mine(self, redis: Redis, command: Callable[[Pipeline], object]) -> None:
        async with redis.pipeline() as pipe:
            try:
                await pipe.watch(self.key)
                if await pipe.get(self.key) == self.token:
                    pipe.multi()  # type: ignore[no-untyped-call]
                    command(pipe)
                    await pipe.execute()
            except WatchError:
                pass  # la place a expiré et changé de mains entre-temps


async def acquire(redis: Redis, name: str, limit: int) -> Slot | None:
    """Une place libre, ou None si toutes sont prises."""
    token = uuid.uuid4().hex
    for number in range(limit):
        key = f"slot:{name}:{number}"
        if await redis.set(key, token, nx=True, ex=TTL_S):
            return Slot(key, token)
    return None
