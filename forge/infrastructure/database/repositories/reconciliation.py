"""Shared execution reconciliation for scheduler and recovery transactions."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.ai.durable import aggregate_task_outputs
from forge.infrastructure.database.models import (
    ExecutionEventModel,
    ExecutionModel,
    TaskExecutionModel,
    WorkflowTaskModel,
)

ACTIVE_TASK_STATUSES = ("READY", "QUEUED", "RUNNING", "RETRY_WAIT")


async def reconcile_execution(session: AsyncSession, execution: ExecutionModel) -> None:
    statuses = list(
        await session.scalars(
            select(TaskExecutionModel.status).where(TaskExecutionModel.execution_id == execution.id)
        )
    )
    if any(status in ACTIVE_TASK_STATUSES for status in statuses):
        return
    if execution.status == "CANCELLING":
        execution.status = "CANCELLED"
    elif all(status == "SUCCEEDED" for status in statuses):
        execution.status = "COMPLETED"
        execution.output = await _leaf_outputs(session, execution.id)
    elif any(status == "TIMED_OUT" for status in statuses):
        execution.status = "TIMED_OUT"
        execution.error = {"code": "TASK_EXECUTION_TIMED_OUT"}
    elif any(status == "FAILED" for status in statuses):
        execution.status = "FAILED"
        execution.error = {"code": "TASK_EXECUTION_FAILED"}
    else:
        return
    execution.completed_at = func.now()
    if execution.status == "COMPLETED":
        outputs: list[Any] = list(
            await session.scalars(
                select(TaskExecutionModel.output).where(
                    TaskExecutionModel.execution_id == execution.id,
                    TaskExecutionModel.status == "SUCCEEDED",
                )
            )
        )
        session.add(
            ExecutionEventModel(
                id=uuid.uuid4(),
                execution_id=execution.id,
                event_type="AI_USAGE_AGGREGATED",
                payload={"usage": aggregate_task_outputs(outputs)},
            )
        )
    session.add(
        ExecutionEventModel(
            id=uuid.uuid4(),
            execution_id=execution.id,
            event_type=f"EXECUTION_{execution.status}",
            payload={},
        )
    )


async def _leaf_outputs(session: AsyncSession, execution_id: uuid.UUID) -> dict[str, Any]:
    rows = await session.execute(
        select(WorkflowTaskModel.task_key, TaskExecutionModel.output)
        .join(TaskExecutionModel)
        .where(
            TaskExecutionModel.execution_id == execution_id,
            TaskExecutionModel.status == "SUCCEEDED",
        )
    )
    outputs = {str(key): output for key, output in rows}
    dependency_lists = await session.scalars(
        select(WorkflowTaskModel.dependencies)
        .join(TaskExecutionModel)
        .where(TaskExecutionModel.execution_id == execution_id)
    )
    flattened = {dependency for dependencies in dependency_lists for dependency in dependencies}
    return {key: value for key, value in outputs.items() if key not in flattened}
