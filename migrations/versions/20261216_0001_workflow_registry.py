"""Create immutable workflow registry.

Revision ID: 20261216_0001
Revises:
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261216_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "workspaces",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "workflows",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id"),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("workspace_id", "name", name="uq_workflow_workspace_name"),
    )
    op.create_table(
        "workflow_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workflow_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workflows.id"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("definition", postgresql.JSONB, nullable=False),
        sa.Column("definition_hash", sa.String(128), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("workflow_id", "version", name="uq_workflow_version"),
    )
    op.create_table(
        "workflow_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workflow_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workflow_versions.id"),
            nullable=False,
        ),
        sa.Column("task_key", sa.String(200), nullable=False),
        sa.Column("handler_name", sa.String(300), nullable=False),
        sa.Column("configuration", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("dependencies", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("timeout_seconds", sa.Integer),
        sa.Column("max_attempts", sa.Integer, nullable=False),
        sa.UniqueConstraint("workflow_version_id", "task_key", name="uq_workflow_task_key"),
        sa.CheckConstraint("max_attempts >= 1", name="ck_workflow_task_max_attempts"),
        sa.CheckConstraint(
            "timeout_seconds IS NULL OR timeout_seconds > 0", name="ck_workflow_task_timeout"
        ),
    )
    op.execute(
        """
        CREATE FUNCTION reject_workflow_version_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'published workflow versions and tasks are immutable';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table in ("workflow_versions", "workflow_tasks"):
        op.execute(
            f"""
            CREATE TRIGGER {table}_immutable_update
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION reject_workflow_version_mutation()
            """
        )


def downgrade() -> None:
    for table in ("workflow_tasks", "workflow_versions"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable_update ON {table}")
    op.execute("DROP FUNCTION IF EXISTS reject_workflow_version_mutation")
    op.drop_table("workflow_tasks")
    op.drop_table("workflow_versions")
    op.drop_table("workflows")
    op.drop_table("workspaces")
