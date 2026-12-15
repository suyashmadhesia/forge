import os

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from forge.infrastructure.database.connectivity import DatabaseConnectivity

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    "FORGE_TEST_DATABASE_URL" not in os.environ,
    reason="set FORGE_TEST_DATABASE_URL to run the real PostgreSQL smoke test",
)
async def test_asyncpg_and_sqlalchemy_reach_real_postgresql() -> None:
    database_url = os.environ["FORGE_TEST_DATABASE_URL"]

    database = DatabaseConnectivity(database_url)
    try:
        assert await database.ping()
        assert await database.ping()
    finally:
        await database.close()

    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            value = await connection.exec_driver_sql("SELECT 40 + 2")
            assert value.scalar_one() == 42
    finally:
        await engine.dispose()
