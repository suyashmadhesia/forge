# Forge

Forge is a Python-first, PostgreSQL-backed durable runtime for versioned DAG workflows and optional AI-agent workloads. It is being built as a learning-oriented, research-grade project with explicit execution semantics and reproducible evidence.

> **Current status:** M1–M6 runtime slices are implemented and locally validated; milestone gates are not formally claimed. M7 reproducible benchmarks are next. Production security, deployment, and capacity validation remain incomplete.

## Start here

| Document | Read it for |
|---|---|
| [AGENTS.md](AGENTS.md) | Binding correctness, security, testing, and delivery guardrails |
| [PROJECT_STATE.md](PROJECT_STATE.md) | Current progress, evidence, blockers, and exact next action |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Concise system/module map and implemented contracts |
| [BACKEND_IMPLEMENTATION_PLAN.md](BACKEND_IMPLEMENTATION_PLAN.md) | Full Agile roadmap and milestone gates |
| [docs/learning/INTERVIEW_GUIDE.md](docs/learning/INTERVIEW_GUIDE.md) | Decision explanations and interview preparation |

## Prerequisites

- Docker with Compose v2 for the supported development path.
- Optional host development: Python 3.12+ and [uv](https://docs.astral.sh/uv/).

No manual `pip install` is needed for the container workflow.

## Quick start with Docker

```bash
cp .env.example .env
make build
make up
make check
```

`make up` starts PostgreSQL, the test PostgreSQL instance, migrations, API, scheduler, and one worker. The scheduler recovers expired leases; the worker registers, heartbeats, claims, executes, renews leases, and drains on shutdown.

Useful commands:

```bash
make ps                 # Show container status
make logs               # Follow service logs
make test-integration   # Real PostgreSQL connectivity through both async drivers
make down               # Stop services while retaining database volumes
make clean              # Stop services and delete local database volumes
```

API endpoints:

- `GET http://localhost:8000/health/live` — process liveness.
- `GET http://localhost:8000/health/ready` — PostgreSQL readiness.
- `GET http://localhost:8000/docs` — generated OpenAPI UI for the current health surface.

## Host development

```bash
uv sync --frozen
make db-up
set -a && source .env && set +a
make check
```

The integration test skips unless `FORGE_TEST_DATABASE_URL` is set. CI and the Docker validation path set it explicitly; a skipped integration test is not evidence that PostgreSQL behavior passed.

## One image, multiple containers

The Dockerfile builds one non-root Forge image. The same image supports:

```text
forge-api         Management and health API
forge-scheduler   Bounded expired-lease recovery
forge-worker      Trusted handler execution with claims, leases, and heartbeats
forge-migrate     One-shot Alembic schema migration
```

PostgreSQL uses its own container/image. API, scheduler, workers, and migrations run as separate containers from the same immutable Forge image.

Workers load trusted application handlers from comma-separated modules in `FORGE_WORKER_HANDLER_MODULES`. Each module must expose `HANDLERS = {"handler_name": async_handler}`. Package application modules into a derived Forge image or mount them into the worker container; an empty handler registry cannot execute workflow tasks. Handler names in published workflow definitions must match this mapping.

## Learning and interview approach

Every milestone should produce working software, tests, an architecture update, and a short explanation of:

1. What problem the change solves.
2. Which alternatives were considered and why the selected approach fits.
3. Which invariant or failure mode the tests prove.
4. What the system still does **not** guarantee.

See the [interview guide](docs/learning/INTERVIEW_GUIDE.md) for questions and concise answers based on actual implementation evidence.

## License

MIT; see [LICENSE](LICENSE).
