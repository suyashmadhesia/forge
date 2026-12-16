"""FastAPI telemetry middleware and Prometheus scrape endpoint."""

import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from forge.infrastructure.telemetry.logging import bind_correlation
from forge.infrastructure.telemetry.metrics import HTTP_REQUESTS


def instrument_app(app: FastAPI) -> None:
    FastAPIInstrumentor.instrument_app(app)

    @app.middleware("http")
    async def correlate_and_measure(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        correlation = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        bind_correlation(correlation)
        started = time.monotonic()
        response = await call_next(request)
        response.headers["X-Request-ID"] = correlation
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        HTTP_REQUESTS.labels(
            method=request.method,
            route=route_path,
            status=str(response.status_code),
        ).inc()
        response.headers["Server-Timing"] = f"app;dur={(time.monotonic() - started) * 1000:.2f}"
        return response

    @app.get("/metrics", include_in_schema=False)
    async def metrics(request: Request) -> Response:
        from forge.infrastructure.database.session import Database
        from forge.infrastructure.telemetry.runtime import record_operational_metrics

        database = request.app.state.registry_database
        if isinstance(database, Database):
            async with database.session() as session:
                await record_operational_metrics(session)
            database.record_pool_metrics()
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
