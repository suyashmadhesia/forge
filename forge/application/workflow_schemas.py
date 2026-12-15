"""Serializable workflow definitions shared by API and persistence."""

import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TaskDefinitionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=200, pattern=r"^\S(?:.*\S)?$")
    handler: str = Field(min_length=1, max_length=300)
    dependencies: list[str] = Field(default_factory=list, max_length=1000)
    configuration: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: int | None = Field(default=None, gt=0)
    max_attempts: int = Field(default=1, ge=1, le=100)


class WorkflowDefinitionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tasks: list[TaskDefinitionSchema] = Field(min_length=1, max_length=10_000)


def canonical_definition(definition: WorkflowDefinitionSchema) -> dict[str, Any]:
    return definition.model_dump(mode="json", exclude_none=True)


def definition_hash(definition: WorkflowDefinitionSchema) -> str:
    canonical = canonical_definition(definition)
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
