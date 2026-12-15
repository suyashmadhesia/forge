# Forge Observability and Operations

## Stack

- **Structured logs:** JSON via structlog with `correlation_id` (execution ID for task attempts, request ID for HTTP).
- **Traces:** OpenTelemetry SDK with OTLP/HTTP export to the OpenTelemetry Collector.
- **Metrics:** Prometheus client exposed at `GET /metrics` on the API.
- **Dashboard:** Grafana with a provisioned Prometheus datasource and Forge overview dashboard.

The collector currently uses a debug exporter for local trace inspection. Configure a production backend (Tempo, Jaeger, AWS X-Ray via an appropriate collector exporter) before relying on retained production traces.

## Local services

```bash
docker compose --profile observability up -d --build
```

- API: http://localhost:8000
- Metrics: http://localhost:8000/metrics
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (development credentials from Compose; change for any shared environment)
- OTLP/HTTP collector: http://localhost:4318

## Cardinality and sensitive data

Execution/task/workspace/user IDs are not Prometheus labels. They may appear in logs/traces where needed for diagnosis. Do not log API keys, full prompts, credentials, or sensitive task payloads.

## Initial inspection queries

- `rate(forge_tasks_completed_total[5m])`
- `histogram_quantile(0.95, rate(forge_task_duration_seconds_bucket[5m]))`
- `rate(forge_http_requests_total[5m])`
- `rate(forge_recovered_tasks_total[5m])`
- `rate(forge_outbox_published_total[5m])`

## Current limitations

The initial dashboard covers task/API/recovery/outbox behavior. Queue age, worker capacity, database pool utilization, and full distributed trace persistence require additional instrumentation/backend configuration. Telemetry failure must not become a workflow correctness dependency.
