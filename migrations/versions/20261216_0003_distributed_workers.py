"""Add distributed workers, leases, and task attempts.

Revision ID: 20261216_0003
Revises: 20261216_0002
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261216_0003"
down_revision: str | None = "20261216_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "workers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("hostname", sa.String(255), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column(
            "last_heartbeat_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("capabilities", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column(
            "registered_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("status IN ('ACTIVE','DRAINING','OFFLINE')", name="ck_worker_status"),
    )
    op.create_table(
        "task_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "task_execution_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("task_executions.id"),
            nullable=False,
        ),
        sa.Column(
            "worker_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workers.id"), nullable=False
        ),
        sa.Column("attempt_number", sa.Integer, nullable=False),
        sa.Column("fencing_token", sa.BigInteger, nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("error", postgresql.JSONB),
        sa.UniqueConstraint("task_execution_id", "attempt_number", name="uq_task_attempt_number"),
        sa.CheckConstraint("attempt_number >= 1", name="ck_attempt_number"),
        sa.CheckConstraint("fencing_token >= 1", name="ck_attempt_fencing_token"),
        sa.CheckConstraint(
            "status IN ('RUNNING','SUCCEEDED','FAILED','INTERRUPTED','CANCELLED','TIMED_OUT')",
            name="ck_attempt_status",
        ),
    )
    op.execute(
        """
        CREATE FUNCTION reject_task_attempt_mutation() RETURNS trigger AS $$
        BEGIN
            IF OLD.status <> 'RUNNING' THEN
                RAISE EXCEPTION 'completed task attempts are immutable';
            END IF;
            IF NEW.status = 'RUNNING' THEN
                RAISE EXCEPTION 'a running attempt must transition to a terminal state';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER task_attempts_completion_guard
        BEFORE UPDATE ON task_attempts
        FOR EACH ROW EXECUTE FUNCTION reject_task_attempt_mutation()
        """
    )
    op.execute(
        """
        CREATE FUNCTION reject_task_attempt_delete() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'task attempts are append-only';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER task_attempts_no_delete
        BEFORE DELETE ON task_attempts
        FOR EACH ROW EXECUTE FUNCTION reject_task_attempt_delete()
        """
    )
    op.execute(
        "ALTER TABLE task_executions ADD CONSTRAINT task_executions_lease_owner_fkey "
        "FOREIGN KEY (lease_owner) REFERENCES workers(id)"
    )
    op.create_index(
        "idx_task_expired_leases",
        "task_executions",
        ["lease_expires_at"],
        postgresql_where=sa.text("status = 'RUNNING'"),
    )


def downgrade() -> None:
    op.drop_index("idx_task_expired_leases", table_name="task_executions")
    op.execute("ALTER TABLE task_executions DROP CONSTRAINT task_executions_lease_owner_fkey")
    op.execute("DROP TRIGGER IF EXISTS task_attempts_no_delete ON task_attempts")
    op.execute("DROP TRIGGER IF EXISTS task_attempts_completion_guard ON task_attempts")
    op.execute("DROP FUNCTION IF EXISTS reject_task_attempt_delete")
    op.execute("DROP FUNCTION IF EXISTS reject_task_attempt_mutation")
    op.drop_table("task_attempts")
    op.drop_table("workers")
