"""Consistent public error envelope for domain and persistence failures."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from forge.application.execution_service import (
    ExecutionNotFoundError,
    IdempotencyConflictError,
    WorkflowVersionNotFoundError,
)
from forge.application.worker_service import WorkerDrainingError, WorkerNotFoundError
from forge.application.workflow_service import WorkflowNotFoundError
from forge.core.errors import WorkflowValidationError


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(WorkflowValidationError)
    async def workflow_validation_error(
        request: Request, error: WorkflowValidationError
    ) -> JSONResponse:
        return _error(status.HTTP_422_UNPROCESSABLE_CONTENT, error.code, error.message)

    @app.exception_handler(WorkflowNotFoundError)
    async def workflow_not_found(request: Request, error: WorkflowNotFoundError) -> JSONResponse:
        return _error(status.HTTP_404_NOT_FOUND, error.code, error.message)

    @app.exception_handler(ExecutionNotFoundError)
    async def execution_not_found(request: Request, error: ExecutionNotFoundError) -> JSONResponse:
        return _error(status.HTTP_404_NOT_FOUND, error.code, error.message)

    @app.exception_handler(WorkflowVersionNotFoundError)
    async def version_not_found(
        request: Request, error: WorkflowVersionNotFoundError
    ) -> JSONResponse:
        return _error(status.HTTP_404_NOT_FOUND, error.code, error.message)

    @app.exception_handler(IdempotencyConflictError)
    async def idempotency_conflict(
        request: Request, error: IdempotencyConflictError
    ) -> JSONResponse:
        return _error(status.HTTP_409_CONFLICT, error.code, error.message)

    @app.exception_handler(WorkerNotFoundError)
    async def worker_not_found(request: Request, error: WorkerNotFoundError) -> JSONResponse:
        return _error(status.HTTP_404_NOT_FOUND, error.code, error.message)

    @app.exception_handler(WorkerDrainingError)
    async def worker_draining(request: Request, error: WorkerDrainingError) -> JSONResponse:
        return _error(status.HTTP_409_CONFLICT, error.code, error.message)

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, error: IntegrityError) -> JSONResponse:
        return _error(
            status.HTTP_409_CONFLICT,
            "RESOURCE_CONFLICT",
            "The resource conflicts with an existing record",
        )


def _error(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": {}}},
    )
