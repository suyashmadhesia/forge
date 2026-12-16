"""Bounded SQLAlchemy async engine and session lifecycle."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from pydantic import PostgresDsn
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from forge.settings import Settings


class Database:
    def __init__(self, settings: Settings) -> None:
        self._engine = create_async_engine(
            str(settings.database_url),
            pool_size=settings.database_pool_max_size,
            max_overflow=0,
            pool_timeout=settings.database_pool_acquire_timeout_seconds,
            pool_pre_ping=True,
        )
        self._sessions = async_sessionmaker(self._engine, expire_on_commit=False)

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self._sessions() as session:
            yield session

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        async with self._sessions() as session, session.begin():
            yield session

    def record_pool_metrics(self) -> None:
        from forge.infrastructure.telemetry.metrics import DATABASE_POOL

        pool = self._engine.pool
        if hasattr(pool, "checkedout") and hasattr(pool, "checkedin"):
            DATABASE_POOL.labels(state="checked_out").set(pool.checkedout())
            DATABASE_POOL.labels(state="available").set(pool.checkedin())

    async def close(self) -> None:
        await self._engine.dispose()


def database_from_url(database_url: PostgresDsn | str) -> Database:
    return Database(Settings(database_url=database_url))
