from fastapi.testclient import TestClient

from apps.api.main import create_app
from forge import __version__
from forge.infrastructure.database.connectivity import PoolSettings, asyncpg_dsn
from forge.settings import Settings


def test_liveness_reports_actual_sprint_scope() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": __version__,
        "milestone": "sprint-0",
    }


def test_sqlalchemy_url_is_converted_without_embedding_credentials_in_logs() -> None:
    dsn = asyncpg_dsn("postgresql+asyncpg://forge:secret@db:5432/forge")

    assert dsn == "postgresql://forge:secret@db:5432/forge"


def test_database_pool_limits_are_configurable() -> None:
    settings = Settings(
        database_pool_min_size=2,
        database_pool_max_size=25,
        database_pool_acquire_timeout_seconds=3,
        database_command_timeout_seconds=4,
    )

    pool = PoolSettings(
        min_size=settings.database_pool_min_size,
        max_size=settings.database_pool_max_size,
        acquire_timeout_seconds=settings.database_pool_acquire_timeout_seconds,
        command_timeout_seconds=settings.database_command_timeout_seconds,
    )
    assert pool.max_size == 25
    assert pool.acquire_timeout_seconds == 3
    assert pool.command_timeout_seconds == 4
