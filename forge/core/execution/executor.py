"""Bounded, dependency-aware in-memory async execution."""

import asyncio
from collections.abc import Mapping
from typing import Any

from forge.core.execution.models import ExecutionResult, ExecutionStatus, TaskResult, TaskStatus
from forge.core.task.context import TaskContext
from forge.core.workflow.plan import ExecutionPlan


class InMemoryExecutor:
    def __init__(self, max_concurrency: int = 100) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")
        self._max_concurrency = max_concurrency

    async def execute(
        self,
        plan: ExecutionPlan,
        execution_id: str,
        input: Mapping[str, Any],
    ) -> ExecutionResult:
        remaining_parents = {key: len(parents) for key, parents in plan.dependencies.items()}
        results: dict[str, TaskResult] = {}
        ready = asyncio.Queue[str]()
        for key in plan.initial_ready:
            ready.put_nowait(key)

        running: dict[asyncio.Task[TaskResult], str] = {}
        async with asyncio.TaskGroup() as task_group:
            while len(results) < len(plan.dependencies):
                while not ready.empty() and len(running) < self._max_concurrency:
                    key = ready.get_nowait()
                    task = task_group.create_task(
                        self._run_task(plan, execution_id, input, key, results)
                    )
                    running[task] = key

                if not running:
                    await asyncio.sleep(0)
                    continue

                done, _ = await asyncio.wait(
                    running,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in done:
                    key = running.pop(task)
                    result = task.result()
                    results[key] = result
                    if result.status == TaskStatus.SUCCEEDED:
                        for child in plan.dependents[key]:
                            remaining_parents[child] -= 1
                            if remaining_parents[child] == 0:
                                ready.put_nowait(child)
                    else:
                        self._block_descendants(plan, key, results)

        ordered_results = {key: results[key] for key in plan.topological_order}
        status = (
            ExecutionStatus.COMPLETED
            if all(result.status == TaskStatus.SUCCEEDED for result in results.values())
            else ExecutionStatus.FAILED
        )
        return ExecutionResult.create(execution_id, status, ordered_results)

    async def _run_task(
        self,
        plan: ExecutionPlan,
        execution_id: str,
        input: Mapping[str, Any],
        key: str,
        results: dict[str, TaskResult],
    ) -> TaskResult:
        definition = plan.definition.tasks[key]
        dependency_outputs = {parent: results[parent].output for parent in plan.dependencies[key]}
        context = TaskContext.create(execution_id, dict(input), dependency_outputs)
        try:
            output = await definition.handler(context)
        except Exception as error:
            return TaskResult(key, TaskStatus.FAILED, error=f"{type(error).__name__}: {error}")
        return TaskResult(key, TaskStatus.SUCCEEDED, output=output)

    @staticmethod
    def _block_descendants(
        plan: ExecutionPlan,
        failed_key: str,
        results: dict[str, TaskResult],
    ) -> None:
        pending = list(plan.dependents[failed_key])
        while pending:
            key = pending.pop()
            if key in results:
                continue
            results[key] = TaskResult(
                key,
                TaskStatus.BLOCKED,
                error=f"Blocked by failed ancestor: {failed_key}",
            )
            pending.extend(plan.dependents[key])
