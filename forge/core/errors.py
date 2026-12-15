"""Domain errors with stable machine-readable codes."""

from enum import StrEnum


class ErrorCode(StrEnum):
    EMPTY_WORKFLOW = "EMPTY_WORKFLOW"
    INVALID_TASK_KEY = "INVALID_TASK_KEY"
    DUPLICATE_TASK_KEY = "DUPLICATE_TASK_KEY"
    MISSING_DEPENDENCY = "MISSING_DEPENDENCY"
    SELF_DEPENDENCY = "SELF_DEPENDENCY"
    DUPLICATE_DEPENDENCY = "DUPLICATE_DEPENDENCY"
    CYCLIC_DEPENDENCY = "CYCLIC_DEPENDENCY"
    WORKFLOW_NOT_FOUND = "WORKFLOW_NOT_FOUND"
    EXECUTION_NOT_FOUND = "EXECUTION_NOT_FOUND"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    WORKER_NOT_FOUND = "WORKER_NOT_FOUND"
    WORKER_DRAINING = "WORKER_DRAINING"
    STALE_WORKER = "STALE_WORKER"


class ForgeError(Exception):
    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class WorkflowValidationError(ForgeError):
    """The workflow definition cannot produce a valid execution plan."""
