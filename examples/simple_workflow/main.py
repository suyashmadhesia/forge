"""Run with: uv run python examples/simple_workflow/main.py"""

import asyncio
from typing import cast

from forge.core.execution import InMemoryExecutor
from forge.core.task.context import TaskContext
from forge.core.workflow import TaskDefinition, WorkflowCompiler, WorkflowDefinition


async def search(context: TaskContext) -> list[str]:
    query = cast("str", context.input["query"])
    return [f"{query}: source-1", f"{query}: source-2"]


async def summarize(context: TaskContext) -> str:
    sources = cast("list[str]", context.dependency_outputs["search"])
    return f"Summary of {len(sources)} sources"


async def extract(context: TaskContext) -> list[str]:
    sources = cast("list[str]", context.dependency_outputs["search"])
    return [source.upper() for source in sources]


async def synthesize(context: TaskContext) -> str:
    summary = cast("str", context.dependency_outputs["summarize"])
    facts = cast("list[str]", context.dependency_outputs["extract"])
    return f"{summary}; {len(facts)} extracted facts"


async def main() -> None:
    definition = WorkflowDefinition(
        "research",
        (
            TaskDefinition("search", search),
            TaskDefinition("summarize", summarize, ("search",)),
            TaskDefinition("extract", extract, ("search",)),
            TaskDefinition("synthesize", synthesize, ("summarize", "extract")),
        ),
    )
    plan = WorkflowCompiler().compile(definition)
    result = await InMemoryExecutor(max_concurrency=2).execute(
        plan,
        execution_id="example-1",
        input={"query": "distributed databases"},
    )

    print(f"Execution {result.execution_id}: {result.status}")
    for key, task in result.tasks.items():
        print(f"{key}: {task.status} -> {task.output!r}")


if __name__ == "__main__":
    asyncio.run(main())
