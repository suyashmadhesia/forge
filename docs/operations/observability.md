# Forge Observability and Operations

## Stack

- **Structured logs:** JSON via structlog with `correlation_id` (execution ID for task attempts, request ID for HTTP).
- **Traces:** OpenTelemetry SDK with OTLP/HTTP export to the OpenTelemetry Collector.
- **Metrics:** Prometheus client exposed at `GET /metrics` on the API.
- **Dashboard:** Grafana with a provisioned Prometheus datasource and Forge overview dashboard.

The collector exports to debug logs and a local Tempo instance with 24-hour block retention. This provides retained local traces, not production backup/durability certification. Configure an appropriate production backend and retention policy before deployment.

## Local services

```bash
docker compose --profile observability up -d --build
```

- API: http://localhost:8000
- Metrics: http://localhost:8000/metrics
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (development credentials from Compose; change for any shared environment)
- OTLP/HTTP collector: http://localhost:4318
- Tempo: http://localhost:3200
- Scheduler metrics: http://localhost:9001/metrics
- Worker metrics: http://localhost:9002/metrics

## Cardinality and sensitive data

Execution/task/workspace/user IDs are not Prometheus labels. They may appear in logs/traces where needed for diagnosis. Do not log API keys, full prompts, credentials, or sensitive task payloads.

## Initial inspection queries

- `rate(forge_tasks_completed_total[5m])`
- `histogram_quantile(0.95, rate(forge_task_duration_seconds_bucket[5m]))`
- `rate(forge_http_requests_total[5m])`
- `rate(forge_recovered_tasks_total[5m])`
- `rate(forge_outbox_published_total[5m])`
- `max(forge_queue_oldest_age_seconds)`
- `forge_worker_capacity`
- `forge_database_pool_connections`
- `max(forge_outbox_backlog)`

See [M5/M6 gate evidence and runbooks](m5-m6-gate.md) for inspection APIs, failure diagnosis, and validation commands.

## Current limitations

Local Tempo retention is 24 hours and is not production backup evidence. Queue age is sampled at scrape/recovery boundaries, and pool metrics are process-local. Telemetry failure must not become a workflow correctness dependency.
