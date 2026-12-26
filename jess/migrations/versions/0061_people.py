"""
People and companies, their addresses, who an item is with, and when a person can be reached

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    APP_ROLE,
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0061"
down_revision: str | None = "0060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("organisations", "people", "contact_addresses", "item_people")


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"))


def _named(table: str, *more: sa.Column | sa.ForeignKeyConstraint) -> None:
    """One row for each page."""
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("page_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        *more,
        user_fk(table),
        _fk(table, "page_id", "brain_pages"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("page_id", name=op.f(f"uq_{table}_page_id")),
    )


def _create_addresses() -> None:
    table = "contact_addresses"
    checks = {
        "of": "num_nonnulls(person_id, organisation_id) = 1",
        "channel": "channel IN ('email', 'phone', 'slack', 'whatsapp', 'linkedin')",
        "address": "address = btrim(address) AND length(address) BETWEEN 1 AND 320",
        "claimed_by": "length(claimed_by) BETWEEN 1 AND 300",
    }
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("person_id", sa.Uuid(), nullable=True),
        sa.Column("organisation_id", sa.Uuid(), nullable=True),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("claimed_by", sa.Text(), nullable=True),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{table}_{name}")) for name, check in checks.items()),
        user_fk(table),
        _fk(table, "person_id", "people"),
        _fk(table, "organisation_id", "organisations"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    )
    op.create_index(
        "uq_contact_addresses_of",
        table,
        ["person_id", "organisation_id", "channel", sa.text("lower(address)")],
        unique=True,
        postgresql_nulls_not_distinct=True,
    )
    op.create_index(op.f("ix_contact_addresses_organisation_id"), table, ["organisation_id"])


def _create_item_people() -> None:
    table = "item_people"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        user_fk(table),
        item_fk(table),
        _fk(table, "person_id", "people"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("item_id", "person_id", name=op.f(f"uq_{table}_item_id_person_id")),
    )
    op.create_index(op.f("ix_item_people_person_id"), table, ["person_id"])
    op.add_column("items", sa.Column("reach_people", sa.Boolean(), server_default=sa.false(), nullable=False))


def _of(check: str) -> None:
    op.drop_constraint(op.f("ck_opening_hours_of"), "opening_hours", type_="check")
    op.create_check_constraint(op.f("ck_opening_hours_of"), "opening_hours", check)


def _add_hours_of_people() -> None:
    op.add_column("opening_hours", sa.Column("person_id", sa.Uuid(), nullable=True))
    op.add_column("opening_hours", sa.Column("claimed_by", sa.Text(), nullable=True))
    op.create_foreign_key(op.f("fk_opening_hours_person_id_people"), "opening_hours", "people", ["person_id"], ["id"])
    _of("num_nonnulls(place_id, item_id, mode, person_id) = 1")
    op.create_check_constraint(
        op.f("ck_opening_hours_claimed_by"),
        "opening_hours",
        "claimed_by IS NULL OR (person_id IS NOT NULL AND length(claimed_by) BETWEEN 1 AND 300)",
    )
    # Those that count, and the latest claim beside them
    for name, where in (("person_id", "claimed_by IS NULL"), ("person_id_claimed", "claimed_by IS NOT NULL")):
        op.create_index(
            f"uq_opening_hours_{name}", "opening_hours", ["person_id"], unique=True, postgresql_where=sa.text(where)
        )


def _delete_hours_of_people() -> None:
    # The command layer's trigger refuses a write outside a command, such as this one
    for table in ("time_ranges", "opening_hours"):
        op.execute(f"ALTER TABLE {table} DISABLE TRIGGER record_change")
    op.execute(
        "DELETE FROM time_ranges USING opening_hours"
        " WHERE opening_hours.id = time_ranges.opening_hours_id AND opening_hours.person_id IS NOT NULL"
    )
    op.execute("DELETE FROM opening_hours WHERE person_id IS NOT NULL")
    for table in ("time_ranges", "opening_hours"):
        op.execute(f"ALTER TABLE {table} ENABLE TRIGGER record_change")


def upgrade() -> None:
    _named("organisations")
    _named(
        "people",
        sa.Column("organisation_id", sa.Uuid(), nullable=True),
        _fk("people", "organisation_id", "organisations"),
    )
    op.create_index(op.f("ix_people_organisation_id"), "people", ["organisation_id"])
    _create_addresses()
    _create_item_people()
    _add_hours_of_people()
    script = "".join(protect_user_rows(table) + record_changes(table) for table in TABLES)
    # The app account updates only the columns of `items` it is given
    run_sql_script(script + f"GRANT UPDATE (reach_people) ON items TO {APP_ROLE};")


def downgrade() -> None:
    _delete_hours_of_people()
    op.drop_constraint(op.f("ck_opening_hours_claimed_by"), "opening_hours", type_="check")
    _of("num_nonnulls(place_id, item_id, mode) = 1")
    op.drop_column("opening_hours", "claimed_by")
    op.drop_column("opening_hours", "person_id")
    op.drop_column("items", "reach_people")
    for table in reversed(TABLES):
        op.drop_table(table)
