"""Trusted task-worker process entrypoint."""

import asyncio

from forge.infrastructure.database.session import Database
from forge.infrastructure.telemetry.logging import configure_logging
from forge.infrastructure.telemetry.tracing import configure_tracing
from forge.runtime.handlers import load_handlers
from forge.runtime.process import install_signal_handlers
from forge.runtime.worker import WorkerProcess
from forge.settings import get_settings


async def serve() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    configure_tracing("forge-worker", settings.otel_exporter_otlp_endpoint)
    if settings.metrics_enabled:
        from prometheus_client import start_http_server

        start_http_server(settings.metrics_port, settings.metrics_host)
    database = Database(settings)
    stop = asyncio.Event()
    install_signal_handlers(stop)
    try:
        await WorkerProcess(database, settings, load_handlers(settings.worker_handler_modules)).run(
            stop
        )
    finally:
        await database.close()


def run() -> None:
    asyncio.run(serve())


if __name__ == "__main__":
    run()
