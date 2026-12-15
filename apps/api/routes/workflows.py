"""Workflow registry HTTP adapter; business rules remain in the application service."""

import uuid

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from apps.api.dependencies import WorkflowServiceDependency, WorkspaceId
from forge.application.workflow_schemas import WorkflowDefinitionSchema
from forge.application.workflow_service import WorkflowRecord

router = APIRouter(prefix="/api/v1/workflows", tags=["workflows"])


class CreateWorkflowRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    definition: WorkflowDefinitionSchema


class PublishVersionRequest(BaseModel):
    definition: WorkflowDefinitionSchema


class WorkflowResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None
    version: int
    version_id: uuid.UUID
    definition_hash: str

    @classmethod
    def from_record(cls, record: WorkflowRecord) -> "WorkflowResponse":
        return cls(
            id=record.id,
            workspace_id=record.workspace_id,
            name=record.name,
            description=record.description,
            version=record.version,
            version_id=record.version_id,
            definition_hash=record.definition_hash,
        )


@router.post("", response_model=WorkflowResponse, status_code=status.HTTP_201_CREATED)
async def create_workflow(
    request: CreateWorkflowRequest,
    workspace_id: WorkspaceId,
    service: WorkflowServiceDependency,
) -> WorkflowResponse:
    record = await service.create_workflow(
        workspace_id, request.name, request.description, request.definition
    )
    return WorkflowResponse.from_record(record)


@router.post(
    "/{workflow_id}/versions", response_model=WorkflowResponse, status_code=status.HTTP_201_CREATED
)
async def publish_version(
    workflow_id: uuid.UUID,
    request: PublishVersionRequest,
    workspace_id: WorkspaceId,
    service: WorkflowServiceDependency,
) -> WorkflowResponse:
    record = await service.publish_version(workspace_id, workflow_id, request.definition)
    return WorkflowResponse.from_record(record)


@router.get("/{workflow_id}", response_model=WorkflowResponse)
async def get_workflow(
    workflow_id: uuid.UUID,
    workspace_id: WorkspaceId,
    service: WorkflowServiceDependency,
) -> WorkflowResponse:
    record = await service.get_workflow(workspace_id, workflow_id)
    return WorkflowResponse.from_record(record)
