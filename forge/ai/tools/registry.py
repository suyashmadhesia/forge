"""Inspectable tool registration, permission checks, and bounded invocation."""

import asyncio
from dataclasses import dataclass
from typing import Any

from forge.ai.models import AIToolPermissionError
from forge.core.task.context import TaskContext
from forge.core.task.handler import TaskHandler


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: str
    handler: TaskHandler
    input_schema: dict[str, Any]
    permissions: frozenset[str]
    timeout_seconds: int
    idempotent: bool


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, definition: ToolDefinition) -> None:
        if definition.name in self._tools:
            raise ValueError(f"Duplicate tool: {definition.name}")
        self._tools[definition.name] = definition

    def resolve(self, name: str, granted_permissions: frozenset[str]) -> ToolDefinition:
        try:
            tool = self._tools[name]
        except KeyError as error:
            raise AIToolPermissionError(f"Unknown tool: {name}") from error
        if not tool.permissions <= granted_permissions:
            raise AIToolPermissionError(f"Missing permissions for tool: {name}")
        return tool

    async def invoke(
        self,
        name: str,
        context: TaskContext,
        granted_permissions: frozenset[str],
        call_count: int,
        max_calls: int = 10,
    ) -> object:
        if max_calls < 1 or call_count < 0 or call_count >= max_calls:
            raise AIToolPermissionError("Tool call budget exhausted")
        tool = self.resolve(name, granted_permissions)
        async with asyncio.timeout(tool.timeout_seconds):
            return await tool.handler(context)
