"""Explicit inputs available to one in-memory task invocation."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any


@dataclass(frozen=True, slots=True)
class TaskContext:
    execution_id: str
    input: MappingProxyType[str, Any]
    dependency_outputs: MappingProxyType[str, Any]
    checkpoint: MappingProxyType[str, Any] | None = None
    idempotency_key: str = ""

    @classmethod
    def create(
        cls,
        execution_id: str,
        input: dict[str, Any],
        dependency_outputs: dict[str, Any],
        checkpoint: dict[str, Any] | None = None,
        idempotency_key: str = "",
    ) -> "TaskContext":
        return cls(
            execution_id=execution_id,
            input=MappingProxyType(input.copy()),
            dependency_outputs=MappingProxyType(dependency_outputs.copy()),
            checkpoint=MappingProxyType(checkpoint.copy()) if checkpoint is not None else None,
            idempotency_key=idempotency_key,
        )
