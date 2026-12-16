"""Protocol implemented by asynchronous M1 task handlers."""

from typing import Any, Protocol

from forge.core.task.context import TaskContext


class TaskHandler(Protocol):
    async def __call__(self, context: TaskContext) -> Any: ...
