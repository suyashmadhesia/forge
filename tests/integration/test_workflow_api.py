import os
import uuid

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from forge.infrastructure.database.models import WorkspaceModel
from forge.infrastructure.database.session import database_from_url

pytestmark = pytest.mark.integration


def test_workflow_registry_http_create_and_get() -> None:
    database_url = os.environ.get("FORGE_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("set FORGE_TEST_DATABASE_URL to run API integration tests")

    async def create_workspace(workspace_id: uuid.UUID) -> None:
        database = database_from_url(database_url)
        async with database.transaction() as session:
            session.add(WorkspaceModel(id=workspace_id, name="http-test"))
        await database.close()

    workspace_id = uuid.uuid4()
    import asyncio

    asyncio.run(create_workspace(workspace_id))
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/workflows",
            headers={"X-Workspace-ID": str(workspace_id)},
            json={
                "name": "http-workflow",
                "definition": {"tasks": [{"key": "only", "handler": "example.only"}]},
            },
        )
        assert response.status_code == 201, response.text
        created = response.json()
        assert created["version"] == 1

        response = client.get(
            f"/api/v1/workflows/{created['id']}",
            headers={"X-Workspace-ID": str(workspace_id)},
        )
        assert response.status_code == 200, response.text
        assert response.json()["name"] == "http-workflow"
