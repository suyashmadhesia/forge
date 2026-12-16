"""FastAPI composition root; business capabilities arrive in later milestones."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from apps.api.errors import register_error_handlers
from apps.api.routes.cancellation import router as cancellation_router
from apps.api.routes.executions import router as execution_router
from apps.api.routes.workers import router as worker_router
from apps.api.routes.workflows import router as workflow_router
from apps.api.telemetry import instrument_app
from forge import __version__
from forge.infrastructure.database.connectivity import DatabaseConnectivity, PoolSettings
from forge.infrastructure.database.session import Database
from forge.infrastructure.telemetry.logging import configure_logging
from forge.infrastructure.telemetry.tracing import configure_tracing
from forge.settings import get_settings


class HealthResponse(BaseModel):
    status: str
    version: str
    milestone: str


class ReadinessResponse(BaseModel):
    status: str
    database: str


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    configure_tracing("forge-api", settings.otel_exporter_otlp_endpoint)
    app.state.database = DatabaseConnectivity(
        settings.database_url,
        PoolSettings(
            min_size=settings.database_pool_min_size,
            max_size=settings.database_pool_max_size,
            acquire_timeout_seconds=settings.database_pool_acquire_timeout_seconds,
            command_timeout_seconds=settings.database_command_timeout_seconds,
        ),
    )
    app.state.registry_database = Database(settings)
    try:
        yield
    finally:
        await app.state.database.close()
        await app.state.registry_database.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Forge API",
        version=__version__,
        description=(
            "M2 workflow registry and health surface; execution APIs are not implemented yet."
        ),
        lifespan=lifespan,
    )
    app.include_router(workflow_router)
    app.include_router(execution_router)
    app.include_router(worker_router)
    app.include_router(cancellation_router)
    instrument_app(app)
    register_error_handlers(app)

    @app.get("/health/live", tags=["operations"])
    async def liveness() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__, milestone="sprint-0")

    @app.get("/health/ready", tags=["operations"])
    async def readiness() -> JSONResponse:
        try:
            database_ready = await app.state.database.ping()
        except (OSError, TimeoutError):
            database_ready = False
        response = ReadinessResponse(
            status="ready" if database_ready else "not_ready",
            database="up" if database_ready else "unavailable",
        )
        return JSONResponse(
            status_code=status.HTTP_200_OK
            if database_ready
            else status.HTTP_503_SERVICE_UNAVAILABLE,
            content=response.model_dump(),
        )

    return app


app = create_app()


def run() -> None:
    settings = get_settings()
    uvicorn.run(
        "apps.api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    run()
