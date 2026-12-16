"""Bounded operational snapshots from authoritative PostgreSQL state."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.infrastructure.database.models import OutboxEventModel, TaskExecutionModel
from forge.infrastructure.telemetry.metrics import OUTBOX_BACKLOG, QUEUE_OLDEST_AGE


async def record_operational_metrics(session: AsyncSession) -> None:
    oldest = await session.scalar(
        select(func.extract("epoch", func.now() - func.min(TaskExecutionModel.available_at))).where(
            TaskExecutionModel.status.in_(("READY", "QUEUED", "RETRY_WAIT")),
            TaskExecutionModel.available_at <= func.now(),
        )
    )
    backlog = await session.scalar(
        select(func.count())
        .select_from(OutboxEventModel)
        .where(OutboxEventModel.published_at.is_(None))
    )
    QUEUE_OLDEST_AGE.set(max(0, float(oldest or 0)))
    OUTBOX_BACKLOG.set(int(backlog or 0))
