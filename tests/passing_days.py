"""Weeks that pass: what happened so far is that much older, as the triggers never let a test write it."""

import psycopg

from tests.databases import ScratchDatabase

AGES = {
    "items": ("created_at", "done_at"),
    "change_sets": ("created_at",),
    "item_events": ("created_at",),
}


def days_pass(database: ScratchDatabase, days: int) -> None:
    """All that happened so far is that much older. As a superuser, with no trigger acting on it."""
    url = database.admin_url.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(url) as connection:
        connection.execute("SET LOCAL session_replication_role = replica")
        for table, columns in AGES.items():
            older = ", ".join(f"{column} = {column} - make_interval(days => {days})" for column in columns)
            connection.execute(f"UPDATE {table} SET {older}".encode())  # noqa: S608 - the names above
