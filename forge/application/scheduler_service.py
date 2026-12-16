"""Durable single-node scheduling use cases; distributed claims arrive in M3."""

import uuid
from dataclasses import dataclass
from typing import Any, Protocol

from forge.core.task.handler import TaskHandler


@dataclass(frozen=True, slots=True)
class ClaimedTask:
    id: uuid.UUID
    attempt_id: uuid.UUID
    worker_id: uuid.UUID
    fencing_token: int
    execution_id: uuid.UUID
    task_key: str
    handler_name: str
    input: dict[str, Any]
    dependency_outputs: dict[str, Any]
    timeout_seconds: int | None
    checkpoint: dict[str, Any] | None
    idempotency_key: str


class SchedulerRepository(Protocol):
    async def claim_next(self, worker_id: uuid.UUID, lease_seconds: int) -> ClaimedTask | None: ...

    async def complete(
        self,
        task_execution_id: uuid.UUID,
        worker_id: uuid.UUID,
        fencing_token: int,
        output: Any,
        error: dict[str, Any] | None,
    ) -> None: ...


class HandlerRegistry:
    def __init__(self) -> None:
        self._handlers: dict[str, TaskHandler] = {}

    def register(self, name: str, handler: TaskHandler) -> None:
        if not name or name in self._handlers:
            raise ValueError(f"Handler name must be non-empty and unique: {name}")
        self._handlers[name] = handler

    def resolve(self, name: str) -> TaskHandler:
        try:
            return self._handlers[name]
        except KeyError as error:
            raise LookupError(f"No handler registered for {name}") from error


class SchedulerService:
    def __init__(self, handlers: HandlerRegistry) -> None:
        self._handlers = handlers

    async def execute(self, claimed: ClaimedTask) -> tuple[Any, dict[str, Any] | None]:
        try:
            handler = self._handlers.resolve(claimed.handler_name)
            from forge.core.task.context import TaskContext

            context = TaskContext.create(
                str(claimed.execution_id),
                claimed.input,
                claimed.dependency_outputs,
                checkpoint=claimed.checkpoint,
                idempotency_key=claimed.idempotency_key,
            )
            output = await handler(context)
        except Exception as error:
            return None, {"type": type(error).__name__, "message": str(error)}
        return output, None
