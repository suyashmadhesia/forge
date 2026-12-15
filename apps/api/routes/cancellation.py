"""Execution cancellation HTTP adapter."""

import uuid

from fastapi import APIRouter, status

from apps.api.dependencies import CancellationServiceDependency, WorkspaceId

router = APIRouter(prefix="/api/v1/executions", tags=["executions"])


@router.post("/{execution_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
async def cancel_execution(
    execution_id: uuid.UUID,
    workspace_id: WorkspaceId,
    service: CancellationServiceDependency,
) -> dict[str, str]:
    await service.request(workspace_id, execution_id)
    return {"status": "CANCELLING"}
