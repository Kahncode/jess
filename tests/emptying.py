"""
Giving a test's database to the next test: emptied until nothing tells it from a new copy of the template, or not at all.

A copy is a thousand files, a quarter of the time of all the tests. Emptying one takes a few hundredths of a second.
"""

from dataclasses import dataclass
from typing import LiteralString

import psycopg
from psycopg import sql

# What a migration can change: how many rows there are, and the last transaction that wrote one. A change writes the
# row again in a later transaction, and a removal leaves one less
_CATALOGS = ("attribute", "attrdef", "constraint", "index", "namespace", "policy", "proc", "rewrite", "trigger", "type")
# Not by transaction: emptying a table writes here
_RELATIONS: LiteralString = """
    SELECT md5(string_agg(concat_ws('|', oid, relname, relnamespace, relowner, relkind, relacl, reloptions,
        relrowsecurity, relforcerowsecurity, relpersistence), ',' ORDER BY oid)) FROM pg_class WHERE oid >= 16384
"""
_DATABASE: LiteralString = """
    SELECT concat_ws('|', datdba, datacl, datconnlimit, (SELECT array_agg(setconfig) FROM pg_db_role_setting
        WHERE setdatabase = d.oid)) FROM pg_database d WHERE datname = current_database()
"""
_TABLES: LiteralString = (
    "SELECT relname::text FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace"
)
_OTHERS: LiteralString = """
    SELECT pg_terminate_backend(pid, 10000) FROM pg_stat_activity
    WHERE datname = current_database() AND pid <> pg_backend_pid()
"""


@dataclass(frozen=True)
class Fresh:
    """A new copy: its schema, and the rows the migrations wrote, by table."""

    schema: tuple[str, ...]
    rows: dict[str, str]


def _schema(admin: psycopg.Connection) -> tuple[str, ...]:
    written = "SELECT concat(count(*), '|', max(xmin::text::bigint)) FROM {}"
    queries = [sql.SQL(written).format(sql.Identifier(f"pg_{name}")) for name in _CATALOGS]
    parts = sql.SQL(", ").join(
        sql.SQL("({})").format(query) for query in [*queries, sql.SQL(_RELATIONS), sql.SQL(_DATABASE)]
    )
    return admin.execute(sql.SQL("SELECT {}").format(parts)).fetchone() or ()


def _filled(admin: psycopg.Connection) -> list[str]:
    """The tables with rows. A table whose file is empty has none, and isn't opened."""
    held = [name for (name,) in admin.execute(sql.SQL("{} AND pg_relation_size(oid) > 0").format(sql.SQL(_TABLES)))]
    return sorted(held)


def _rows(admin: psycopg.Connection, tables: list[str]) -> dict[str, str]:
    query = "SELECT coalesce(md5(string_agg(t::text, ',' ORDER BY t::text)), '') FROM {} t"
    return {name: admin.execute(sql.SQL(query).format(sql.Identifier(name))).fetchone()[0] for name in tables}  # pyright: ignore[reportOptionalSubscript]


def look(admin: psycopg.Connection) -> Fresh:
    return Fresh(_schema(admin), _rows(admin, _filled(admin)))


def emptied(admin: psycopg.Connection, fresh: Fresh) -> bool:
    """
    Take a test's rows out of its database. False: it isn't as new, so it can't be another test's.

    `admin`: a superuser's connection to it, in autocommit.
    """
    admin.execute(_OTHERS)
    if _schema(admin) != fresh.schema or _rows(admin, list(fresh.rows)) != fresh.rows:
        return False
    names = [name for name in _filled(admin) if name not in fresh.rows]
    tables = [sql.Identifier(name) for name in names]
    with admin.transaction():
        # No trigger, so none refuses or records it, and no foreign key
        admin.execute("SET LOCAL session_replication_role = replica")
        for table in tables:
            admin.execute(sql.SQL("DELETE FROM {}").format(table))
        for (name,) in admin.execute(
            "SELECT sequencename::text FROM pg_sequences WHERE last_value IS NOT NULL"
        ).fetchall():
            admin.execute(sql.SQL("ALTER SEQUENCE {} RESTART").format(sql.Identifier(name)))
    if tables:
        # Their files are cut to nothing, so the next rows are in the order they are written, as in a new table
        admin.execute(sql.SQL("VACUUM (INDEX_CLEANUP ON) {}").format(sql.SQL(", ").join(tables)))
        admin.execute("SELECT pg_clear_relation_stats('public', name) FROM unnest(%s::text[]) name", (names,))
    return _filled(admin) == sorted(fresh.rows)
