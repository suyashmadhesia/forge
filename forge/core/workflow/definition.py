"""Immutable workflow definitions; no persistence or framework types."""

from dataclasses import dataclass
from types import MappingProxyType

from forge.core.errors import ErrorCode, WorkflowValidationError
from forge.core.task.handler import TaskHandler


@dataclass(frozen=True, slots=True)
class TaskDefinition:
    key: str
    handler: TaskHandler
    dependencies: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.key or self.key.strip() != self.key:
            raise WorkflowValidationError(
                ErrorCode.INVALID_TASK_KEY,
                "Task keys must be non-empty and trimmed",
            )
        if len(self.key) > 200:
            raise WorkflowValidationError(
                ErrorCode.INVALID_TASK_KEY,
                "Task keys must not exceed 200 characters",
            )


@dataclass(frozen=True, slots=True)
class WorkflowDefinition:
    name: str
    tasks: MappingProxyType[str, TaskDefinition]

    def __init__(self, name: str, tasks: tuple[TaskDefinition, ...]) -> None:
        if not name or name.strip() != name:
            raise WorkflowValidationError(
                ErrorCode.INVALID_TASK_KEY,
                "Workflow name must be non-empty and trimmed",
            )
        if not tasks:
            raise WorkflowValidationError(
                ErrorCode.EMPTY_WORKFLOW,
                "Workflow must contain at least one task",
            )

        task_map: dict[str, TaskDefinition] = {}
        for task in tasks:
            if task.key in task_map:
                raise WorkflowValidationError(
                    ErrorCode.DUPLICATE_TASK_KEY,
                    f"Duplicate task key: {task.key}",
                )
            task_map[task.key] = task

        object.__setattr__(self, "name", name)
        object.__setattr__(self, "tasks", MappingProxyType(task_map))
