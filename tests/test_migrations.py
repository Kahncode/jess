"""Migrations apply and roll back on a real PostgreSQL, and leave the schema the models describe."""

from typing import LiteralString

import psycopg
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from pydantic import SecretStr
from sqlalchemy import create_engine, pool

from jess.db.database import sqlalchemy_url
from jess.db.models import Base
from jess.migrate import LATEST, include_object, migration_config, newest_migration
from tests.conftest import ScratchDatabase
from tests.databases import migrate

# Everything a migration can create or change in the database, but Alembic's own version table
SNAPSHOT_QUERIES: dict[str, LiteralString] = {
    "relations": """
        SELECT c.relname, c.relkind::text, pg_get_userbyid(c.relowner)::text, coalesce(c.relacl::text, '')
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relname NOT LIKE 'alembic\\_version%'
    """,
    "types": """
        SELECT t.typname::text FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
        WHERE n.nspname = 'public' AND t.typtype IN ('e', 'd', 'r', 'm')
    """,
    "routines": """
        SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public'
    """,
    # Effective privileges: an ACL left empty and one spelling out the defaults are the same
    "privileges": """
        SELECT 'database', a.grantee::regrole::text, a.privilege_type
        FROM pg_database, aclexplode(coalesce(datacl, acldefault('d', datdba))) a WHERE datname = current_database()
        UNION ALL SELECT 'schema', a.grantee::regrole::text, a.privilege_type
        FROM pg_namespace, aclexplode(coalesce(nspacl, acldefault('n', nspowner))) a WHERE nspname = 'public'
        UNION ALL SELECT 'default ' || defaclobjtype::text, a.grantee::regrole::text, a.privilege_type
        FROM pg_default_acl, aclexplode(defaclacl) a
    """,
}


def snapshot(database: ScratchDatabase) -> dict[str, list[tuple]]:
    with database.owner_connection() as connection:
        return {name: sorted(connection.execute(query).fetchall()) for name, query in SNAPSHOT_QUERIES.items()}


def test_migrations_apply_roll_back_and_apply_again(
    empty_database: ScratchDatabase, migrated_database: ScratchDatabase
) -> None:
    before = snapshot(empty_database)

    migrate(empty_database.owner_url, "head")
    migrated = snapshot(empty_database)
    tables = {name for name, kind, *_ in migrated["relations"] if kind == "r"}
    assert {"worker_ticks", "procrastinate_jobs"} <= tables
    # The copy the other tests get is the same, its rights included
    assert snapshot(migrated_database) == migrated

    migrate(empty_database.owner_url, "base", down=True)
    assert snapshot(empty_database) == before

    migrate(empty_database.owner_url, "head")
    assert snapshot(empty_database) == migrated


def test_the_newest_migration_is_named_so_two_branches_adding_one_conflict() -> None:
    assert LATEST.read_text(encoding="utf-8").strip() == newest_migration(migration_config())


def test_models_match_the_migrated_schema(migrated_database: ScratchDatabase) -> None:
    url = SecretStr(migrated_database.owner_url.render_as_string(hide_password=False))
    engine = create_engine(sqlalchemy_url(url), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_object": include_object})
        assert compare_metadata(context, Base.metadata) == []
    engine.dispose()


def test_the_app_account_owns_nothing_and_cannot_change_the_schema(migrated_database: ScratchDatabase) -> None:
    with migrated_database.owner_connection() as connection:
        owned = connection.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE pg_get_userbyid(c.relowner) = 'jess_app' AND n.nspname NOT IN ('pg_catalog', 'information_schema')"
        ).fetchall()
    assert owned == []

    statements: list[LiteralString] = [
        "CREATE TABLE intruder (id int)",
        "CREATE TEMPORARY TABLE intruder (id int)",
        "CREATE SCHEMA intruder",
        "ALTER TABLE worker_ticks ADD COLUMN intruder int",
        "DROP TABLE worker_ticks",
        "TRUNCATE worker_ticks",
    ]
    refused = []
    with psycopg.connect(migrated_database.app_url.render_as_string(hide_password=False), autocommit=True) as app:
        for statement in statements:
            try:
                app.execute(statement)
            except psycopg.errors.InsufficientPrivilege:
                refused.append(statement)
    assert refused == statements


def test_google_places_and_what_was_said_of_places_go_with_the_ids_only_migration(
    empty_database: ScratchDatabase,
) -> None:
    """D103: what is stored of Google's places goes, both ways; a typed address stays without its position."""
    migrate(empty_database.owner_url, "0050")
    with empty_database.owner_connection() as connection:
        [(user,)] = connection.execute("INSERT INTO users (id) VALUES (uuidv7()) RETURNING id").fetchall()
        connection.execute("ALTER TABLE places DISABLE TRIGGER USER")
        connection.execute(
            "INSERT INTO places (id, user_id, source, name, address, latitude, longitude, source_ref, untrusted) VALUES"
            " (uuidv7(), %(user)s, 'google', 'Zephyr', 'Quai 7', 50.87, 4.35, 'shop', true),"
            " (uuidv7(), %(user)s, 'home', NULL, '12 Example Street', 50.85, 4.35, NULL, false)",
            {"user": user},
        )
        connection.execute("ALTER TABLE places ENABLE TRIGGER USER")

    migrate(empty_database.owner_url, "0051")

    with empty_database.owner_connection() as connection:
        assert connection.execute("SELECT source, address FROM places").fetchall() == [("home", "12 Example Street")]
        connection.execute("ALTER TABLE places DISABLE TRIGGER USER")
        connection.execute(
            "INSERT INTO places (id, user_id, source, address, source_ref, untrusted)"
            " VALUES (uuidv7(), %s, 'google', 'the shop', 'shop', false)",
            [user],
        )
        connection.execute("ALTER TABLE places ENABLE TRIGGER USER")
    migrate(empty_database.owner_url, "0050", down=True)
    with empty_database.owner_connection() as connection:
        assert connection.execute("SELECT source, latitude FROM places").fetchall() == [("home", None)]
