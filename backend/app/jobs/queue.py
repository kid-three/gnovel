"""Queue background jobs on Redis for the ARQ worker. Tests replace get_queue."""

from functools import lru_cache
from typing import Any, Protocol

from arq import ArqRedis, create_pool
from arq.connections import RedisSettings

from app.core.config import get_settings


class JobQueue(Protocol):
    async def enqueue(self, function: str, *args: Any) -> None: ...


class ArqQueue:
    def __init__(self, redis_url: str):
        self._settings = RedisSettings.from_dsn(redis_url)
        self._pool: ArqRedis | None = None

    async def enqueue(self, function: str, *args: Any) -> None:
        if self._pool is None:
            self._pool = await create_pool(self._settings)
        await self._pool.enqueue_job(function, *args)


@lru_cache
def get_queue() -> JobQueue:
    return ArqQueue(get_settings().redis_url)
