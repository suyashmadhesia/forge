# Forge

Forge is a Python-first, PostgreSQL-backed durable runtime for versioned DAG workflows and optional AI-agent workloads. It is being built as a learning-oriented, research-grade project with explicit execution semantics and reproducible evidence.

> **Current status: Sprint 0.** The repository contains engineering foundations and health/connectivity checks only. DAG execution, durable workflows, distributed workers, recovery, and AI capabilities are not implemented yet.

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

`make up` starts PostgreSQL, the test PostgreSQL instance, and the health-only API. The scheduler, worker, and migration commands exist as explicit placeholders and are not started because their milestones have not been implemented.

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
forge-api         Current health API; management endpoints arrive in M2
forge-scheduler   Explicit placeholder until M2/M3
forge-worker      Explicit placeholder until M3
forge-migrate     Explicit placeholder until the first M2 schema migration
```

PostgreSQL uses its own container/image. Production-like deployments will run API, scheduler, workers, and migrations as separate containers from the same immutable Forge image.

## Learning and interview approach

Every milestone should produce working software, tests, an architecture update, and a short explanation of:

1. What problem the change solves.
2. Which alternatives were considered and why the selected approach fits.
3. Which invariant or failure mode the tests prove.
4. What the system still does **not** guarantee.

See the [interview guide](docs/learning/INTERVIEW_GUIDE.md) for questions and concise answers based on actual implementation evidence.

## License

MIT; see [LICENSE](LICENSE).
