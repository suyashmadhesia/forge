import asyncio
import os
import uuid
from collections.abc import AsyncIterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from forge.application.workflow_schemas import WorkflowDefinitionSchema, definition_hash
from forge.application.workflow_service import WorkflowNotFoundError, WorkflowService
from forge.infrastructure.database.models import WorkspaceModel
from forge.infrastructure.database.repositories.workflows import SqlAlchemyWorkflowRepository
from forge.infrastructure.database.session import Database, database_from_url

pytestmark = pytest.mark.integration


@pytest.fixture
async def database() -> AsyncIterator[Database]:
    database_url = os.environ.get("FORGE_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("set FORGE_TEST_DATABASE_URL to run registry integration tests")
    os.environ["FORGE_DATABASE_URL"] = database_url
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    await asyncio.to_thread(command.upgrade, config, "head")
    database = database_from_url(database_url)
    async with database.transaction() as session:
        for table in ("workflow_tasks", "workflow_versions", "workflows", "workspaces"):
            await session.execute(text(f"TRUNCATE {table} CASCADE"))
    yield database
    await database.close()


async def create_workspace(database: Database, name: str) -> uuid.UUID:
    workspace_id = uuid.uuid4()
    async with database.transaction() as session:
        session.add(WorkspaceModel(id=workspace_id, name=name))
    return workspace_id


def definition(handler: str = "research.search") -> WorkflowDefinitionSchema:
    return WorkflowDefinitionSchema.model_validate(
        {
            "tasks": [
                {"key": "search", "handler": handler},
                {"key": "summarize", "handler": "research.summarize", "dependencies": ["search"]},
            ]
        }
    )


async def test_registry_persists_immutable_versions_and_hashes(database: Database) -> None:
    workspace_id = await create_workspace(database, "research")
    async with database.transaction() as session:
        service = WorkflowService(SqlAlchemyWorkflowRepository(session))
        created = await service.create_workflow(workspace_id, "research", None, definition())

    async with database.transaction() as session:
        service = WorkflowService(SqlAlchemyWorkflowRepository(session))
        published = await service.publish_version(
            workspace_id, created.id, definition("research.search.v2")
        )

    assert created.version == 1
    assert published.version == 2
    assert created.definition_hash != published.definition_hash
    assert created.definition_hash == definition_hash(definition())

    async with database.transaction() as session:
        service = WorkflowService(SqlAlchemyWorkflowRepository(session))
        retrieved = await service.get_workflow(workspace_id, created.id)
    assert retrieved.version == 2


async def test_workspace_scope_does_not_leak_workflow_existence(database: Database) -> None:
    first_workspace = await create_workspace(database, "first")
    second_workspace = await create_workspace(database, "second")
    async with database.transaction() as session:
        service = WorkflowService(SqlAlchemyWorkflowRepository(session))
        created = await service.create_workflow(first_workspace, "private", None, definition())

    async with database.transaction() as session:
        service = WorkflowService(SqlAlchemyWorkflowRepository(session))
        with pytest.raises(WorkflowNotFoundError):
            await service.get_workflow(second_workspace, created.id)


async def test_concurrent_version_publication_allocates_distinct_versions(
    database: Database,
) -> None:
    workspace_id = await create_workspace(database, "concurrent")
    async with database.transaction() as session:
        service = WorkflowService(SqlAlchemyWorkflowRepository(session))
        created = await service.create_workflow(workspace_id, "versions", None, definition())

    async def publish() -> int:
        async with database.transaction() as session:
            service = WorkflowService(SqlAlchemyWorkflowRepository(session))
            record = await service.publish_version(workspace_id, created.id, definition())
            return record.version

    versions = await asyncio.gather(publish(), publish())

    assert sorted(versions) == [2, 3]


async def test_published_version_update_is_rejected_by_database(database: Database) -> None:
    workspace_id = await create_workspace(database, "immutable")
    async with database.transaction() as session:
        service = WorkflowService(SqlAlchemyWorkflowRepository(session))
        created = await service.create_workflow(workspace_id, "immutable", None, definition())

    async with database.session() as session:
        with pytest.raises(Exception, match="immutable"):
            await session.execute(
                text("UPDATE workflow_versions SET definition_hash = 'changed' WHERE id = :id"),
                {"id": created.version_id},
            )
        await session.rollback()
