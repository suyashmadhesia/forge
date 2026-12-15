# ADR-0014: AWS production direction and evidence-gated scalability

- Status: Accepted direction; capacity targets unvalidated
- Date: 2026-12-16
- Decision owners: Forge project owner and contributors
- Related decisions: ADR-0003, ADR-0004, ADR-0006, ADR-0007, ADR-0012, ADR-0013

## Context

Forge is intended to become a full-scale production application deployed on AWS. The project owner's planning targets are:

- **Initial production target:** 1,000 new DAG executions per second.
- **Long-term research goals:** millions of concurrently active DAG executions and up to 10,000 new DAG executions per second.
- Horizontal worker growth and the option to introduce Redis, Kafka, or another broker when justified.
- Avoid unnecessary rewrites by establishing sound concurrency, persistence, and protocol boundaries early.

These are requirements and research targets, not claims about the current Sprint 0 implementation. The original architecture intentionally defers AWS and external brokers until runtime semantics and measurements exist.

## Decision drivers

- Preserve correctness under horizontal scaling and partial failure.
- Make capacity limits explicit rather than hiding them behind unbounded pools/queues.
- Avoid coupling domain semantics to a particular database, broker, or AWS service.
- Support independent API, scheduler, and worker scaling.
- Control database connections, payload growth, tenant fairness, and recovery load.
- Make infrastructure changes from reproducible evidence rather than anticipated scale alone.

## Capacity model

At the initial target of 1,000 DAG executions/second with an average of `T` tasks per DAG, the system must sustain at least:

```text
1,000 × T task attempts/second, before retries and recovery
```

For `T = 10`, that is 10,000 initial task attempts/second. The long-term 10,000 DAG/s goal would imply 100,000 initial task attempts/second for the same DAG shape. Each attempt may require claim, attempt insert, heartbeat/renewal, result/event/outbox writes, and dependency propagation. Actual write amplification must be measured.

Millions of active executions also imply large ready/running/event datasets. Retention, partitioning, indexing, payload externalization, and recovery scans become primary design concerns. Average task duration, DAG shape, payload size, retry rate, and workspace distribution are required before meaningful infrastructure sizing.

## Considered options

1. Preserve PostgreSQL authority and modular ports; evolve dispatch/storage through benchmarks and ADRs.
2. Add Redis/Kafka and AWS-specific services immediately around unimplemented runtime semantics.
3. Assume a single vertically scaled PostgreSQL/worker deployment will meet the targets.

## Decision

Adopt AWS as the production deployment direction and preserve the current correctness boundaries. Build horizontal scaling into process and data contracts from the start, but introduce each new infrastructure component only after a measured bottleneck and an ADR.

Initial AWS candidate mapping, to be validated during deployment milestones:

| Forge concern | Candidate | Important constraint |
|---|---|---|
| API/scheduler/worker compute | ECS on Fargate initially; EKS only if operational requirements justify it | Separate services/auto-scaling signals from one image |
| PostgreSQL authority | Aurora PostgreSQL/RDS PostgreSQL | Version/locking/query behavior must match integration tests |
| Connection concentration | RDS Proxy where beneficial | Does not increase database write capacity or remove bounded pools |
| Large payloads/checkpoints | S3 with metadata/references in PostgreSQL | Size limits, encryption, retention, and consistent references |
| Secrets | AWS Secrets Manager/SSM with IAM task roles | No secrets in images, definitions, or logs |
| Telemetry | CloudWatch and/or OpenTelemetry collector to selected backends | Telemetry is not correctness authority |
| Optional dispatch optimization | MSK/Kafka, SQS, or Redis only after an ADR | PostgreSQL remains authoritative unless explicitly redesigned |
| Deployment/network | Multi-AZ, private subnets, load balancer, migration job | Backup/restore, failover, and rollback must be rehearsed |

Implement bounded asyncpg pooling now for the health/readiness adapter. M2 must define SQLAlchemy pool sizing, acquisition/query timeouts, transaction discipline, and how application pools interact with RDS Proxy. No global pool-size number is accepted without load evidence.

## Scaling evolution path

1. **Correct modular baseline:** Stateless API, idempotent commands, immutable versions, explicit transactions, bounded pools, horizontal workers, database-time leases, and stable idempotency/fencing contracts.
2. **Single-region multi-AZ:** Independently scale API/scheduler/workers; tune PostgreSQL indexes/partitions and pool limits; externalize large payloads when justified.
3. **Dispatch optimization:** Measure polling/claim contention. Consider notification-assisted wake-up or broker dispatch while preserving transactional state/claim correctness and idempotent consumers.
4. **Data lifecycle/volume:** Partition high-volume attempts/events/outbox, enforce retention, archive cold history, and validate query plans at representative scale.
5. **Fairness/backpressure:** Per-workspace quotas, admission control, bounded queues, load shedding, and autoscaling based on queue age/capacity rather than CPU alone.
6. **Sharding only with evidence:** A workspace-consistent routing/sharding design requires an ADR covering cross-shard uniqueness, idempotency, migrations, rebalancing, recovery, outbox ordering, and operational ownership. Do not scatter one execution's dependent writes across shards without a correctness design.

## Consequences

### Positive

- Domain and application contracts remain useful as infrastructure evolves.
- AWS service choices are explicit and replaceable at adapter/deployment boundaries.
- Capacity discussions use workload math and measurements rather than unsupported claims.

### Negative / trade-offs

- Avoiding rewrites does not mean avoiding change: broker dispatch, partitioning, and sharding can require substantial migrations and protocol work.
- Multi-AZ/region infrastructure adds cost and operational complexity.
- Backpressure means the API may reject or delay work rather than accept unlimited executions.

### Risks and mitigations

- **Connection exhaustion:** Bounded per-process pools, RDS Proxy evaluation, acquisition timeouts, and database connection budgets.
- **Database write amplification:** Measure claims/events/heartbeats; batch where semantics permit; avoid per-task polling/heartbeat designs at extreme scale without evidence.
- **Hot workspaces/partitions:** Fair scheduling, quotas, and workspace-aware capacity experiments.
- **Recovery storms:** Bounded reaper batches, backoff/jitter, and recovery-load tests.
- **Premature broker/shard complexity:** ADR plus reproducible bottleneck evidence and migration/failure analysis.

## Validation

Current validation is limited to bounded-pool unit/integration behavior and container health. Before claiming each capacity level, publish:

- DAG shape, task duration, payload size, retry rate, and workspace distribution.
- Sustained arrival rate and active execution count.
- API/scheduler/worker counts and per-process concurrency/pool settings.
- RDS/Proxy/broker configuration and resource metrics.
- Throughput, p50/p95/p99 latency, error/backpressure rates, recovery time, and duplicate attempts.
- Raw results, commit, AWS region/AZ topology, and reproducible infrastructure/configuration.

A 1,000 DAG/s initial-capacity claim, 10,000 DAG/s long-term claim, or millions-active claim is prohibited until a representative AWS experiment demonstrates it with correctness checks enabled.

## Follow-up

- M2: SQLAlchemy pool/transaction policy and representative query plans.
- M3/M4: horizontal worker and recovery-storm experiments.
- M6/M7: autoscaling signals, AWS benchmark harness, and capacity reports.
- M8: ECS/Fargate infrastructure, multi-AZ deployment, RDS Proxy evaluation, backup/restore, and production threat model.
