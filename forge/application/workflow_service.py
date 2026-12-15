"""Workflow registry use cases and transaction ownership."""

import uuid
from dataclasses import dataclass
from typing import Protocol

from forge.application.workflow_schemas import WorkflowDefinitionSchema, definition_hash
from forge.core.errors import ErrorCode, ForgeError
from forge.core.task.context import TaskContext
from forge.core.workflow import TaskDefinition, WorkflowCompiler, WorkflowDefinition


class WorkflowRepository(Protocol):
    async def create_workflow(
        self,
        workspace_id: uuid.UUID,
        name: str,
        description: str | None,
        definition: WorkflowDefinitionSchema,
        definition_hash: str,
    ) -> "WorkflowRecord": ...

    async def publish_version(
        self,
        workspace_id: uuid.UUID,
        workflow_id: uuid.UUID,
        definition: WorkflowDefinitionSchema,
        definition_hash: str,
    ) -> "WorkflowRecord": ...

    async def get_workflow(
        self, workspace_id: uuid.UUID, workflow_id: uuid.UUID
    ) -> "WorkflowRecord": ...


@dataclass(frozen=True, slots=True)
class WorkflowRecord:
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None
    version: int
    version_id: uuid.UUID
    definition_hash: str


class WorkflowService:
    def __init__(self, repository: WorkflowRepository) -> None:
        self._repository = repository

    async def create_workflow(
        self,
        workspace_id: uuid.UUID,
        name: str,
        description: str | None,
        definition: WorkflowDefinitionSchema,
    ) -> WorkflowRecord:
        self._validate_definition(definition)
        return await self._repository.create_workflow(
            workspace_id, name, description, definition, definition_hash(definition)
        )

    async def publish_version(
        self,
        workspace_id: uuid.UUID,
        workflow_id: uuid.UUID,
        definition: WorkflowDefinitionSchema,
    ) -> WorkflowRecord:
        self._validate_definition(definition)
        return await self._repository.publish_version(
            workspace_id, workflow_id, definition, definition_hash(definition)
        )

    async def get_workflow(self, workspace_id: uuid.UUID, workflow_id: uuid.UUID) -> WorkflowRecord:
        return await self._repository.get_workflow(workspace_id, workflow_id)

    @staticmethod
    def _validate_definition(definition: WorkflowDefinitionSchema) -> None:
        async def persisted_handler(context: TaskContext) -> None:
            return None

        tasks = tuple(
            TaskDefinition(task.key, persisted_handler, tuple(task.dependencies))
            for task in definition.tasks
        )
        WorkflowCompiler().compile(WorkflowDefinition("persisted", tasks))


class WorkflowNotFoundError(ForgeError):
    def __init__(self) -> None:
        super().__init__(ErrorCode.WORKFLOW_NOT_FOUND, "Workflow was not found in this workspace")
