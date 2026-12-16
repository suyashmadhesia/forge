"""Immutable in-memory execution outcomes."""

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Any


class TaskStatus(StrEnum):
    BLOCKED = "BLOCKED"
    READY = "READY"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class ExecutionStatus(StrEnum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class TaskResult:
    task_key: str
    status: TaskStatus
    output: Any = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    execution_id: str
    status: ExecutionStatus
    tasks: MappingProxyType[str, TaskResult]

    @classmethod
    def create(
        cls,
        execution_id: str,
        status: ExecutionStatus,
        tasks: dict[str, TaskResult],
    ) -> "ExecutionResult":
        return cls(
            execution_id=execution_id,
            status=status,
            tasks=MappingProxyType(tasks.copy()),
        )
