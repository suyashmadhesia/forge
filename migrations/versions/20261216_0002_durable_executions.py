"""Create durable execution state and append-only events.

Revision ID: 20261216_0002
Revises: 20261216_0001
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261216_0002"
down_revision: str | None = "20261216_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id"),
            nullable=False,
        ),
        sa.Column(
            "workflow_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workflows.id"),
            nullable=False,
        ),
        sa.Column(
            "workflow_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workflow_versions.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("input", postgresql.JSONB, nullable=False),
        sa.Column("output", postgresql.JSONB),
        sa.Column("error", postgresql.JSONB),
        sa.Column("idempotency_key", sa.String(255)),
        sa.Column(
            "parent_execution_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("executions.id")
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ("
            "'PENDING','RUNNING','COMPLETED','FAILED','CANCELLING','CANCELLED','TIMED_OUT'"
            ")",
            name="ck_execution_status",
        ),
    )
    op.create_index(
        "uq_execution_workspace_idempotency",
        "executions",
        ["workspace_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "idx_execution_workspace", "executions", ["workspace_id", sa.text("created_at DESC")]
    )
    op.create_table(
        "task_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("executions.id"),
            nullable=False,
        ),
        sa.Column(
            "workflow_task_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workflow_tasks.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("attempt_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("lease_owner", postgresql.UUID(as_uuid=True)),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("fencing_token", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("input", postgresql.JSONB),
        sa.Column("output", postgresql.JSONB),
        sa.Column("error", postgresql.JSONB),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("execution_id", "workflow_task_id", name="uq_execution_workflow_task"),
        sa.CheckConstraint(
            "status IN ("
            "'BLOCKED','READY','QUEUED','RUNNING','RETRY_WAIT','SUCCEEDED',"
            "'FAILED','CANCELLED','TIMED_OUT'"
            ")",
            name="ck_task_execution_status",
        ),
        sa.CheckConstraint("attempt_count >= 0", name="ck_task_attempt_count"),
        sa.CheckConstraint("fencing_token >= 0", name="ck_task_fencing_token"),
    )
    op.create_index(
        "idx_task_ready",
        "task_executions",
        ["available_at", "created_at"],
        postgresql_where=sa.text("status IN ('QUEUED','RETRY_WAIT')"),
    )
    op.create_table(
        "execution_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("executions.id"),
            nullable=False,
        ),
        sa.Column(
            "task_execution_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("task_executions.id")
        ),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("payload", postgresql.JSONB, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("idx_events_execution", "execution_events", ["execution_id", "created_at"])
    op.execute(
        """
        CREATE FUNCTION reject_execution_event_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'execution events are append-only';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER execution_events_append_only
        BEFORE UPDATE OR DELETE ON execution_events
        FOR EACH ROW EXECUTE FUNCTION reject_execution_event_mutation()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS execution_events_append_only ON execution_events")
    op.execute("DROP FUNCTION IF EXISTS reject_execution_event_mutation")
    op.drop_table("execution_events")
    op.drop_table("task_executions")
    op.drop_table("executions")
