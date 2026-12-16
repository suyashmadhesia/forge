import asyncio
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from apps.api.main import create_app
from forge.application.workflow_schemas import WorkflowDefinitionSchema
from forge.application.workflow_service import WorkflowService
from forge.infrastructure.database.models import ExecutionModel, WorkspaceModel
from forge.infrastructure.database.repositories.executions import SqlAlchemyExecutionRepository
from forge.infrastructure.database.repositories.workflows import SqlAlchemyWorkflowRepository
from forge.infrastructure.database.session import Database, database_from_url

pytestmark = pytest.mark.integration


def test_execution_creation_is_idempotent_and_inspectable() -> None:
    database_url = os.environ.get("FORGE_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("set FORGE_TEST_DATABASE_URL to run execution API tests")

    async def create_workspace(workspace_id: uuid.UUID) -> None:
        database = database_from_url(database_url)
        async with database.transaction() as session:
            session.add(WorkspaceModel(id=workspace_id, name="execution-test"))
        await database.close()

    import asyncio

    workspace_id = uuid.uuid4()
    asyncio.run(create_workspace(workspace_id))
    headers = {"X-Workspace-ID": str(workspace_id)}
    with TestClient(create_app()) as client:
        workflow = client.post(
            "/api/v1/workflows",
            headers=headers,
            json={
                "name": f"execution-{uuid.uuid4()}",
                "definition": {
                    "tasks": [
                        {"key": "root", "handler": "example.root"},
                        {"key": "child", "handler": "example.child", "dependencies": ["root"]},
                    ]
                },
            },
        )
        assert workflow.status_code == 201, workflow.text
        workflow_id = workflow.json()["id"]
        payload = {"workflow_id": workflow_id, "version": 1, "input": {"value": 42}}
        idempotent_headers = {**headers, "Idempotency-Key": f"run-{uuid.uuid4()}"}

        first = client.post("/api/v1/executions", headers=idempotent_headers, json=payload)
        assert first.status_code == 201, first.text
        second = client.post("/api/v1/executions", headers=idempotent_headers, json=payload)
        assert second.status_code == 201, second.text
        assert second.json()["id"] == first.json()["id"]

        execution_id = first.json()["id"]
        tasks = client.get(f"/api/v1/executions/{execution_id}/tasks", headers=headers)
        assert tasks.status_code == 200, tasks.text
        assert {task["task_key"]: task["status"] for task in tasks.json()} == {
            "root": "READY",
            "child": "BLOCKED",
        }

        events = client.get(f"/api/v1/executions/{execution_id}/events", headers=headers)
        assert events.status_code == 200, events.text
        assert [event["event_type"] for event in events.json()] == ["EXECUTION_CREATED"]
        empty_page = client.get(
            f"/api/v1/executions/{execution_id}/events?limit=1&offset=1", headers=headers
        )
        assert empty_page.status_code == 200
        assert empty_page.json() == []
        assert (
            client.get(
                f"/api/v1/executions/{execution_id}/events?limit=501", headers=headers
            ).status_code
            == 422
        )

        workers = client.get("/api/v1/workers?limit=10&offset=0")
        assert workers.status_code == 200
        assert isinstance(workers.json(), list)

        conflict = client.post(
            "/api/v1/executions",
            headers=idempotent_headers,
            json={**payload, "input": {"value": 43}},
        )
        assert conflict.status_code == 409, conflict.text
        assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_concurrent_idempotent_starts_return_one_execution(database: Database) -> None:
    workspace_id = uuid.uuid4()
    idempotency_key = f"concurrent-{uuid.uuid4()}"
    async with database.transaction() as session:
        session.add(WorkspaceModel(id=workspace_id, name="concurrent-execution"))
        await session.flush()
        workflow = await WorkflowService(SqlAlchemyWorkflowRepository(session)).create_workflow(
            workspace_id,
            "concurrent-execution",
            None,
            WorkflowDefinitionSchema.model_validate(
                {"tasks": [{"key": "root", "handler": "root"}]}
            ),
        )

    async def start() -> uuid.UUID:
        async with database.transaction() as session:
            record = await SqlAlchemyExecutionRepository(session).start(
                workspace_id, workflow.id, 1, {"value": 42}, idempotency_key
            )
            return record.id

    execution_ids = await asyncio.gather(start(), start())

    assert execution_ids[0] == execution_ids[1]
    async with database.session() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(ExecutionModel)
            .where(ExecutionModel.workspace_id == workspace_id)
        )
        assert count == 1
