import asyncio
import os
from collections.abc import AsyncIterator, Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from forge.infrastructure.database.session import Database, database_from_url


@pytest.fixture(scope="session", autouse=True)
def migrate_test_database() -> Iterator[None]:
    database_url = os.environ.get("FORGE_TEST_DATABASE_URL")
    if database_url is None:
        yield
        return
    os.environ["FORGE_DATABASE_URL"] = database_url
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    asyncio.run(asyncio.to_thread(command.upgrade, config, "head"))
    yield


@pytest.fixture
async def database() -> AsyncIterator[Database]:
    database_url = os.environ.get("FORGE_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("set FORGE_TEST_DATABASE_URL to run integration tests")
    database = database_from_url(database_url)
    async with database.transaction() as session:
        await session.execute(
            text(
                "TRUNCATE execution_events, task_executions, executions, "
                "workflow_tasks, workflow_versions, workflows, workspaces CASCADE"
            )
        )
    yield database
    await database.close()
