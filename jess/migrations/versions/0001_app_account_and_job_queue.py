"""
The app account's privileges, the worker's ticks and procrastinate's job queue

The owner account runs the migrations and owns every table. The app account (`jess_app`) only reads and writes rows:
it can't create, alter or drop a table, nor a temporary one. Both accounts exist before the first migration.

Revision ID: 0001
Revises:
Create Date: 2026-12-19
"""

from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "jess_app"
PROCRASTINATE_SCHEMA = Path(__file__).parents[1] / "sql" / "procrastinate_03.12.00.sql"
PROCRASTINATE_TABLES = (
    "procrastinate_events",
    "procrastinate_periodic_defers",
    "procrastinate_jobs",
    "procrastinate_workers",
)
PROCRASTINATE_TYPES = (
    "procrastinate_job_to_defer_v2",
    "procrastinate_lock_mode",
    "procrastinate_job_event_type",
    "procrastinate_job_status",
)


def _run_sql_script(sql: str) -> None:
    """Run SQL with several statements as is, on the driver: no bind parameters, no `%` formatting."""
    op.get_bind().connection.driver_connection.execute(sql.encode())  # pyright: ignore[reportOptionalMemberAccess]


def upgrade() -> None:
    # Nobody but the owner and the app account connects, and nobody creates objects in the schema or temporary tables.
    # Tables the owner creates from now on are readable and writable by the app account
    _run_sql_script(f"""
        DO $$ BEGIN
            EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
            EXECUTE format('GRANT CONNECT ON DATABASE %I TO {APP_ROLE}', current_database());
        END $$;
        REVOKE ALL ON SCHEMA public FROM PUBLIC;
        GRANT USAGE ON SCHEMA public TO {APP_ROLE};
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE};
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE};
    """)

    op.create_table(
        "worker_ticks",
        sa.Column("worker", sa.Text(), nullable=False),
        sa.Column("ticked_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("worker", name=op.f("pk_worker_ticks")),
    )

    _run_sql_script(PROCRASTINATE_SCHEMA.read_text(encoding="utf-8"))


def downgrade() -> None:
    tables = ", ".join(PROCRASTINATE_TABLES)
    types = ", ".join(PROCRASTINATE_TYPES)
    # Routines first, with the triggers that call them: tables and types are used by the routines' signatures
    _run_sql_script(f"""
        DO $$ DECLARE routine regprocedure; BEGIN
            FOR routine IN
                SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = 'public' AND p.proname LIKE 'procrastinate\\_%'
            LOOP
                EXECUTE format('DROP ROUTINE %s CASCADE', routine);
            END LOOP;
        END $$;
        DROP TABLE {tables};
        DROP TYPE {types};
    """)

    op.drop_table("worker_ticks")

    _run_sql_script(f"""
        ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM {APP_ROLE};
        ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM {APP_ROLE};
        REVOKE USAGE ON SCHEMA public FROM {APP_ROLE};
        GRANT USAGE ON SCHEMA public TO PUBLIC;
        DO $$ BEGIN
            EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM {APP_ROLE}', current_database());
            EXECUTE format('GRANT CONNECT, TEMPORARY ON DATABASE %I TO PUBLIC', current_database());
        END $$;
    """)
