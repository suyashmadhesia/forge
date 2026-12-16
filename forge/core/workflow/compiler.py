"""Pure validation and deterministic compilation of workflow DAGs."""

import heapq
from types import MappingProxyType

from forge.core.errors import ErrorCode, WorkflowValidationError
from forge.core.workflow.definition import WorkflowDefinition
from forge.core.workflow.plan import ExecutionPlan


class WorkflowCompiler:
    def compile(self, definition: WorkflowDefinition) -> ExecutionPlan:
        dependencies = self._validate_dependencies(definition)
        dependents = self._build_dependents(definition, dependencies)
        topological_order = self._topological_order(dependencies, dependents)
        initial_ready = tuple(sorted(key for key, parents in dependencies.items() if not parents))

        return ExecutionPlan(
            definition=definition,
            topological_order=topological_order,
            dependencies=MappingProxyType(dependencies),
            dependents=MappingProxyType(dependents),
            initial_ready=initial_ready,
        )

    @staticmethod
    def _validate_dependencies(definition: WorkflowDefinition) -> dict[str, tuple[str, ...]]:
        dependencies: dict[str, tuple[str, ...]] = {}
        for key, task in definition.tasks.items():
            seen: set[str] = set()
            for dependency in task.dependencies:
                if dependency == key:
                    raise WorkflowValidationError(
                        ErrorCode.SELF_DEPENDENCY,
                        f"Task {key} cannot depend on itself",
                    )
                if dependency not in definition.tasks:
                    raise WorkflowValidationError(
                        ErrorCode.MISSING_DEPENDENCY,
                        f"Task {key} depends on missing task {dependency}",
                    )
                if dependency in seen:
                    raise WorkflowValidationError(
                        ErrorCode.DUPLICATE_DEPENDENCY,
                        f"Task {key} declares duplicate dependency {dependency}",
                    )
                seen.add(dependency)
            dependencies[key] = task.dependencies
        return dependencies

    @staticmethod
    def _build_dependents(
        definition: WorkflowDefinition,
        dependencies: dict[str, tuple[str, ...]],
    ) -> dict[str, tuple[str, ...]]:
        mutable_dependents: dict[str, list[str]] = {key: [] for key in definition.tasks}
        for key, parents in dependencies.items():
            for parent in parents:
                mutable_dependents[parent].append(key)
        return {key: tuple(sorted(children)) for key, children in mutable_dependents.items()}

    @staticmethod
    def _topological_order(
        dependencies: dict[str, tuple[str, ...]],
        dependents: dict[str, tuple[str, ...]],
    ) -> tuple[str, ...]:
        remaining_parents = {key: len(parents) for key, parents in dependencies.items()}
        ready = [key for key, count in remaining_parents.items() if count == 0]
        heapq.heapify(ready)
        order: list[str] = []

        while ready:
            key = heapq.heappop(ready)
            order.append(key)
            for child in dependents[key]:
                remaining_parents[child] -= 1
                if remaining_parents[child] == 0:
                    heapq.heappush(ready, child)

        if len(order) != len(dependencies):
            cyclic_keys = sorted(key for key, count in remaining_parents.items() if count > 0)
            raise WorkflowValidationError(
                ErrorCode.CYCLIC_DEPENDENCY,
                f"Workflow contains a cyclic dependency involving: {', '.join(cyclic_keys)}",
            )
        return tuple(order)
