"""At-least-once outbox publication with idempotent consumer support."""

import uuid
from collections.abc import Awaitable, Callable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.infrastructure.database.models import OutboxEventModel


class SqlAlchemyOutboxRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def publish_next(self, publisher: Callable[[OutboxEventModel], Awaitable[None]]) -> bool:
        event = await self._session.scalar(
            select(OutboxEventModel)
            .where(OutboxEventModel.published_at.is_(None))
            .order_by(OutboxEventModel.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if event is None:
            return False
        event.publish_attempts += 1
        await publisher(event)
        event.published_at = func.now()
        await self._session.flush()
        return True


class IdempotentConsumer:
    def __init__(self) -> None:
        self._seen: set[uuid.UUID] = set()

    def accept(self, event_id: uuid.UUID) -> bool:
        if event_id in self._seen:
            return False
        self._seen.add(event_id)
        return True
