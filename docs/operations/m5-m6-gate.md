# M5/M6 implementation and operational gate evidence

## Scope and guarantees

Forge's AI provider is optional and isolated from scheduling. Model calls and streams are at-least-once task work: an interrupted stream is not resumed at a token boundary. A retry is a new attempt with a new fencing token and may repeat provider calls or external effects. Partial stream content is not committed as a successful result.

## AI behavior

- `AIService.stream()` yields provider-neutral text/usage/finish chunks and reports interruption progress through `AIStreamInterruptedError.chunks_received`.
- OpenAI streaming uses LangChain `astream`; structured output remains non-streaming.
- Per-request output-token and known-cost budgets are enforced. Unknown costs remain unknown; they are not treated as zero.
- Tool invocation enforces permissions, configured timeout, and caller-supplied call budgets.
- `forge.ai.durable.response_output()` creates a serializable result envelope. Successful task commits record `AI_USAGE_RECORDED`; completed executions record `AI_USAGE_AGGREGATED` in the same authoritative transaction boundary.
- Usage events contain counts and optional estimated cost, not prompts or model content. Task output retention still follows the application's normal output policy.

## Reproduce durable AI recovery

Run the real-PostgreSQL integration test:

```bash
docker compose --profile test run --rm --build test \
  pytest tests/integration/test_ai_durable_workflow.py -q
```

The test interrupts an expired attempt, recovers it, executes a fake-provider AI task with attempt/fencing token 2, and verifies per-task and execution-level usage events. It makes no external provider call. Use `examples/ai_research_agent/main.py` for an explicitly opt-in real OpenAI call.

## Operational inspection

- `GET /api/v1/executions/{id}/tasks` — task state and attempt counts.
- `GET /api/v1/executions/{id}/events?limit=100&offset=0` — bounded event history, maximum 500 records per page.
- `GET /api/v1/workers?limit=100&offset=0` — worker status, heartbeat, and capabilities, maximum 500 records per page.
- `GET /metrics` — API and authoritative queue/outbox snapshots.
- Scheduler/worker port 9000 — process-local capacity, lease, recovery, and pool metrics when `FORGE_METRICS_ENABLED=true`.

The development `X-Workspace-ID` header is not authentication. These endpoints must not be publicly exposed before M8 authorization controls.

## Start retained observability

```bash
docker compose --profile observability up -d --build
curl --fail http://localhost:8000/health/ready
curl --fail http://localhost:8000/metrics
curl --fail http://localhost:9001/metrics  # scheduler
curl --fail http://localhost:9002/metrics  # worker
curl --fail http://localhost:3200/ready    # Tempo
```

Grafana is at http://localhost:3000 with Prometheus and Tempo datasources. Tempo retains local blocks for 24 hours in the `forge-tempo-data` volume. This is a local retained backend, not a production durability/backup certification.

## Runbooks

### Stuck or queued tasks

1. Inspect task state and attempts through the execution API.
2. Check `forge_queue_oldest_age_seconds` and `forge_worker_capacity{kind="active"}`.
3. Check worker heartbeats through `/api/v1/workers` and worker logs for registration/drain.
4. If a lease expired, follow `forge_recovered_tasks_total` and `TASK_RETRY_SCHEDULED` events. Do not manually reset fencing tokens or attempt history.
5. If capacity is saturated, reduce new work or scale workers within the PostgreSQL connection budget. M7 must measure the correct sizing.

### Expired leases

1. Locate `TASK_RETRY_SCHEDULED` or `TASK_RECOVERY_EXHAUSTED` in execution events.
2. Inspect worker heartbeat and scheduler recovery logs.
3. Check `forge_lease_renewals_total{outcome="lost"}` and database pool saturation.
4. Expect duplicate external effects to remain possible; use the task idempotency key at external systems.

### Outbox growth

1. Check `forge_outbox_backlog` and publication outcomes.
2. Inspect publisher errors without logging event payloads.
3. Restore the publisher and allow retry; unpublished rows remain durable. Consumers must deduplicate event IDs.

### Database saturation

1. Check `forge_database_pool_connections` per process and total configured replica/pool budgets.
2. Inspect API readiness and slow claim/result/recovery traces in Tempo.
3. Reduce worker concurrency or replicas rather than creating unbounded connections. Query-plan and contention changes require M7 evidence.

### Provider failure or rate limiting

1. Inspect task error type and attempt history without logging prompts/responses.
2. Check `forge_ai_requests_total` and provider timeout/retry configuration.
3. Distinguish provider failure from task lease expiry. A retry may repeat billable model calls.
4. Apply provider backoff and workload limits; do not change scheduler ownership rules for provider failures.

## Alerts and limitations

Prometheus includes initial queue-age, outbox-backlog, and sustained lease-recovery alerts. Thresholds are starting points, not production SLOs. Real provider streaming, AWS process/network failure drills, production trace retention, and capacity targets remain unvalidated until separately demonstrated.
