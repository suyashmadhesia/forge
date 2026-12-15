"""Bounded async PostgreSQL connectivity shared by process entrypoints."""

import asyncio
from dataclasses import dataclass

import asyncpg
from pydantic import PostgresDsn
from sqlalchemy import make_url


def asyncpg_dsn(database_url: PostgresDsn | str) -> str:
    """Convert the canonical SQLAlchemy async URL to asyncpg's DSN format."""
    url = make_url(str(database_url)).set(drivername="postgresql")
    return url.render_as_string(hide_password=False)


@dataclass(frozen=True, slots=True)
class PoolSettings:
    min_size: int = 1
    max_size: int = 10
    acquire_timeout_seconds: float = 5
    command_timeout_seconds: float = 5


class DatabaseConnectivity:
    def __init__(
        self,
        database_url: PostgresDsn | str,
        pool_settings: PoolSettings | None = None,
    ) -> None:
        self._dsn = asyncpg_dsn(database_url)
        self._settings = pool_settings or PoolSettings()
        self._pool: asyncpg.Pool | None = None
        self._pool_lock = asyncio.Lock()

    async def startup(self) -> None:
        async with self._pool_lock:
            if self._pool is None:
                self._pool = await asyncpg.create_pool(
                    dsn=self._dsn,
                    min_size=self._settings.min_size,
                    max_size=self._settings.max_size,
                    command_timeout=self._settings.command_timeout_seconds,
                )

    async def ping(self) -> bool:
        await self.startup()
        if self._pool is None:
            raise RuntimeError("database pool was not initialized")
        async with asyncio.timeout(self._settings.acquire_timeout_seconds):
            async with self._pool.acquire() as connection:
                value: object = await connection.fetchval("SELECT 1")
                return value == 1

    async def close(self) -> None:
        async with self._pool_lock:
            if self._pool is not None:
                await self._pool.close()
                self._pool = None
