"""Validated, immutable input to an executor."""

from dataclasses import dataclass
from types import MappingProxyType

from forge.core.workflow.definition import WorkflowDefinition


@dataclass(frozen=True, slots=True)
class ExecutionPlan:
    definition: WorkflowDefinition
    topological_order: tuple[str, ...]
    dependencies: MappingProxyType[str, tuple[str, ...]]
    dependents: MappingProxyType[str, tuple[str, ...]]
    initial_ready: tuple[str, ...]
