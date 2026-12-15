import pytest
from hypothesis import given
from hypothesis import strategies as st

from forge.core.errors import ErrorCode, WorkflowValidationError
from forge.core.task.context import TaskContext
from forge.core.workflow import TaskDefinition, WorkflowCompiler, WorkflowDefinition


async def noop(context: TaskContext) -> None:
    return None


def task(key: str, *dependencies: str) -> TaskDefinition:
    return TaskDefinition(key=key, handler=noop, dependencies=tuple(dependencies))


def test_linear_graph_has_deterministic_plan() -> None:
    definition = WorkflowDefinition(
        "linear",
        (task("c", "b"), task("a"), task("b", "a")),
    )

    plan = WorkflowCompiler().compile(definition)

    assert plan.topological_order == ("a", "b", "c")
    assert plan.initial_ready == ("a",)
    assert plan.dependencies["c"] == ("b",)
    assert plan.dependents["a"] == ("b",)


def test_ready_tasks_use_task_key_tie_breaking_regardless_of_definition_order() -> None:
    first = WorkflowDefinition("parallel", (task("c"), task("a"), task("b")))
    second = WorkflowDefinition("parallel", (task("b"), task("a"), task("c")))

    first_plan = WorkflowCompiler().compile(first)
    second_plan = WorkflowCompiler().compile(second)

    assert first_plan.topological_order == second_plan.topological_order == ("a", "b", "c")
    assert first_plan.initial_ready == ("a", "b", "c")


def test_empty_workflow_is_rejected() -> None:
    with pytest.raises(WorkflowValidationError) as error:
        WorkflowDefinition("empty", ())

    assert error.value.code == ErrorCode.EMPTY_WORKFLOW


def test_duplicate_task_key_is_rejected() -> None:
    with pytest.raises(WorkflowValidationError) as error:
        WorkflowDefinition("duplicate", (task("a"), task("a")))

    assert error.value.code == ErrorCode.DUPLICATE_TASK_KEY


@pytest.mark.parametrize(
    ("definition", "code"),
    [
        (WorkflowDefinition("missing", (task("a", "unknown"),)), ErrorCode.MISSING_DEPENDENCY),
        (WorkflowDefinition("self", (task("a", "a"),)), ErrorCode.SELF_DEPENDENCY),
        (
            WorkflowDefinition("duplicate", (task("a", "b", "b"), task("b"))),
            ErrorCode.DUPLICATE_DEPENDENCY,
        ),
        (
            WorkflowDefinition("cycle", (task("a", "c"), task("b", "a"), task("c", "b"))),
            ErrorCode.CYCLIC_DEPENDENCY,
        ),
    ],
)
def test_invalid_graph_is_rejected(
    definition: WorkflowDefinition,
    code: ErrorCode,
) -> None:
    with pytest.raises(WorkflowValidationError) as error:
        WorkflowCompiler().compile(definition)

    assert error.value.code == code


def test_task_context_exposes_only_explicit_dependency_outputs() -> None:
    context = TaskContext.create("execution-1", {"query": "databases"}, {"search": ["result"]})

    assert context.execution_id == "execution-1"
    assert context.input["query"] == "databases"
    assert context.dependency_outputs["search"] == ["result"]
    with pytest.raises(TypeError):
        context.input["query"] = "changed"  # type: ignore[index]


@given(
    keys=st.lists(
        st.text(alphabet=st.characters(categories=("Ll", "Nd")), min_size=1, max_size=8),
        min_size=1,
        max_size=20,
        unique=True,
    ),
    data=st.data(),
)
def test_every_compiled_dag_places_dependencies_before_dependents(
    keys: list[str],
    data: st.DataObject,
) -> None:
    ordered_keys = sorted(keys)
    definitions: list[TaskDefinition] = []
    for index, key in enumerate(ordered_keys):
        possible_parents = ordered_keys[:index]
        parent_strategy = (
            st.lists(st.sampled_from(possible_parents), unique=True, max_size=4)
            if possible_parents
            else st.just([])
        )
        parent_list = data.draw(parent_strategy)
        definitions.append(task(key, *parent_list))

    plan = WorkflowCompiler().compile(WorkflowDefinition("property", tuple(definitions)))
    positions = {key: index for index, key in enumerate(plan.topological_order)}

    assert len(positions) == len(keys)
    for key, parents in plan.dependencies.items():
        assert all(positions[parent] < positions[key] for parent in parents)
