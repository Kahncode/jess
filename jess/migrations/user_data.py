"""
SQL that migrations run on tables of user data, so each new table gets the same protection.

- `protect_user_rows`: row-level security on `user_id`, for every table with one.
- `record_changes`: the command layer's trigger, for every table commands write (`jess.commands`): a write is refused
  outside a command, and each row's values before and after are recorded in the command's change set.

And the columns and keys those tables share, for the revisions from 0004 on.
"""

import sqlalchemy as sa
from alembic import op

APP_ROLE = "jess_app"


def protect_user_rows(table: str, column: str = "user_id") -> str:
    """The app account sees and writes only the rows of the transaction's user (`jess.db.user`)."""
    return f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY user_rows ON {table} TO {APP_ROLE}
            USING ({column} = jess_user_id()) WITH CHECK ({column} = jess_user_id());
    """


def record_changes(table: str, key: str = "id") -> str:
    """Writes to the table go through the command layer, which records them. `key` is its one-column primary key."""
    return f"""
        CREATE TRIGGER record_change AFTER INSERT OR UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION jess_record_change('{key}');
    """


def run_sql_script(sql: str) -> None:
    """Run SQL with several statements as is, on the driver: no bind parameters, no `%` formatting."""
    op.get_bind().connection.driver_connection.execute(sql.encode())  # pyright: ignore[reportOptionalMemberAccess]


def user_id_column() -> sa.Column:
    return sa.Column("user_id", sa.Uuid(), nullable=False)


def user_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f(f"fk_{table}_user_id_users"))


def item_fk(table: str, column: str = "item_id") -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], ["items.id"], name=op.f(f"fk_{table}_{column}_items"))


def created_at_column(name: str = "created_at") -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)
