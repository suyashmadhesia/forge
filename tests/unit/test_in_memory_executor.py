import asyncio
from typing import cast

import pytest

from forge.core.execution import ExecutionStatus, InMemoryExecutor, TaskStatus
from forge.core.task.context import TaskContext
from forge.core.task.handler import TaskHandler
from forge.core.workflow import TaskDefinition, WorkflowCompiler, WorkflowDefinition


def task(
    handler: TaskHandler,
    key: str,
    *dependencies: str,
) -> TaskDefinition:
    return TaskDefinition(key=key, handler=handler, dependencies=dependencies)


async def test_linear_tasks_receive_direct_parent_output() -> None:
    calls: list[str] = []

    async def first(context: TaskContext) -> int:
        calls.append("first")
        return cast("int", context.input["value"]) + 1

    async def second(context: TaskContext) -> int:
        calls.append("second")
        return cast("int", context.dependency_outputs["first"]) * 2

    definition = WorkflowDefinition(
        "linear", (task(second, "second", "first"), task(first, "first"))
    )
    plan = WorkflowCompiler().compile(definition)

    result = await InMemoryExecutor().execute(plan, execution_id="run-1", input={"value": 4})

    assert result.status == ExecutionStatus.COMPLETED
    assert calls == ["first", "second"]
    assert result.tasks["second"].output == 10
    assert result.tasks["second"].status == TaskStatus.SUCCEEDED


async def test_independent_tasks_overlap_using_events() -> None:
    both_started = asyncio.Event()
    release = asyncio.Event()
    started = 0

    async def parallel(context: TaskContext) -> str:
        nonlocal started
        started += 1
        if started == 2:
            both_started.set()
        await asyncio.wait_for(both_started.wait(), timeout=1)
        await release.wait()
        return context.execution_id

    definition = WorkflowDefinition("parallel", (task(parallel, "b"), task(parallel, "a")))
    plan = WorkflowCompiler().compile(definition)
    execution = asyncio.create_task(
        InMemoryExecutor().execute(plan, execution_id="run-parallel", input={})
    )

    await asyncio.wait_for(both_started.wait(), timeout=1)
    release.set()
    result = await asyncio.wait_for(execution, timeout=1)

    assert result.status == ExecutionStatus.COMPLETED
    assert {key for key, value in result.tasks.items() if value.status == TaskStatus.SUCCEEDED} == {
        "a",
        "b",
    }


async def test_join_waits_for_all_parents_and_receives_their_outputs() -> None:
    both_parents_started = asyncio.Event()
    release = asyncio.Event()
    started = 0

    async def join(context: TaskContext) -> dict[str, str]:
        return dict(context.dependency_outputs)

    async def parent_a(context: TaskContext) -> str:
        nonlocal started
        started += 1
        if started == 2:
            both_parents_started.set()
        await release.wait()
        return "A"

    async def parent_b(context: TaskContext) -> str:
        nonlocal started
        started += 1
        if started == 2:
            both_parents_started.set()
        await release.wait()
        return "B"

    definition = WorkflowDefinition(
        "join",
        (task(join, "join", "a", "b"), task(parent_a, "a"), task(parent_b, "b")),
    )
    execution = asyncio.create_task(
        InMemoryExecutor().execute(
            WorkflowCompiler().compile(definition),
            execution_id="run-join",
            input={},
        )
    )
    await asyncio.wait_for(both_parents_started.wait(), timeout=1)
    release.set()
    result = await asyncio.wait_for(execution, timeout=1)

    assert set(result.tasks["join"].output) == {"a", "b"}
    assert set(result.tasks["join"].output.values()) == {"A", "B"}


async def test_failure_blocks_descendants_but_allows_independent_branch() -> None:
    independent_finished = asyncio.Event()

    async def fail(context: TaskContext) -> None:
        raise ValueError("deliberate failure")

    async def should_not_run(context: TaskContext) -> None:
        pytest.fail("dependent task ran after parent failure")

    async def independent(context: TaskContext) -> str:
        independent_finished.set()
        return "done"

    definition = WorkflowDefinition(
        "failure",
        (
            task(fail, "fail"),
            task(should_not_run, "child", "fail"),
            task(independent, "independent"),
        ),
    )
    result = await InMemoryExecutor().execute(
        WorkflowCompiler().compile(definition),
        execution_id="run-failure",
        input={},
    )

    assert independent_finished.is_set()
    assert result.status == ExecutionStatus.FAILED
    assert result.tasks["fail"].status == TaskStatus.FAILED
    assert "deliberate failure" in (result.tasks["fail"].error or "")
    assert result.tasks["child"].status == TaskStatus.BLOCKED
    assert result.tasks["independent"].status == TaskStatus.SUCCEEDED
    assert set(result.tasks) == {"fail", "child", "independent"}


async def test_executor_enforces_configured_concurrency_limit() -> None:
    active = 0
    maximum_active = 0
    release = asyncio.Event()
    started = asyncio.Event()

    async def bounded(context: TaskContext) -> None:
        nonlocal active, maximum_active
        active += 1
        maximum_active = max(maximum_active, active)
        started.set()
        await release.wait()
        active -= 1

    definition = WorkflowDefinition(
        "bounded",
        tuple(task(bounded, key) for key in ("a", "b", "c", "d")),
    )
    execution = asyncio.create_task(
        InMemoryExecutor(max_concurrency=2).execute(
            WorkflowCompiler().compile(definition),
            execution_id="run-bounded",
            input={},
        )
    )
    await asyncio.wait_for(started.wait(), timeout=1)
    await asyncio.sleep(0)
    assert maximum_active <= 2
    release.set()
    result = await asyncio.wait_for(execution, timeout=1)

    assert result.status == ExecutionStatus.COMPLETED
    assert maximum_active == 2


async def test_invalid_concurrency_is_rejected() -> None:
    with pytest.raises(ValueError, match="max_concurrency"):
        InMemoryExecutor(max_concurrency=0)
