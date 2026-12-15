"""Bounded-cardinality Prometheus metrics for Forge runtime behavior."""

from prometheus_client import Counter, Histogram

TASKS_COMPLETED = Counter(
    "forge_tasks_completed_total",
    "Tasks reaching a terminal result",
    ["outcome"],
)
TASK_DURATION = Histogram(
    "forge_task_duration_seconds",
    "Task handler duration",
    buckets=(0.01, 0.05, 0.1, 0.5, 1, 5, 10, 30, 60, 300),
)
LEASE_RENEWALS = Counter(
    "forge_lease_renewals_total",
    "Lease renewal attempts",
    ["outcome"],
)
RECOVERED_TASKS = Counter(
    "forge_recovered_tasks_total",
    "Expired tasks recovered",
    ["outcome"],
)
OUTBOX_PUBLISHED = Counter(
    "forge_outbox_published_total",
    "Outbox publication attempts",
    ["outcome"],
)
AI_REQUESTS = Counter(
    "forge_ai_requests_total",
    "AI provider requests",
    ["provider", "outcome"],
)
AI_TOKENS = Counter(
    "forge_ai_tokens_total",
    "AI provider token usage",
    ["provider", "kind"],
)
HTTP_REQUESTS = Counter(
    "forge_http_requests_total",
    "API requests",
    ["method", "route", "status"],
)
