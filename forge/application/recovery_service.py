"""Expired-lease recovery use case."""

from typing import Protocol

from forge.infrastructure.database.repositories.recovery import SqlAlchemyRecoveryRepository
from forge.infrastructure.database.session import Database


class RecoveryRepository(Protocol):
    async def recover_next(self) -> bool: ...


class RecoveryService:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def recover_once(self, batch_size: int = 100) -> int:
        recovered = 0
        for _ in range(batch_size):
            async with self._database.transaction() as session:
                found = await SqlAlchemyRecoveryRepository(session).recover_next()
            if not found:
                break
            recovered += 1
        return recovered
