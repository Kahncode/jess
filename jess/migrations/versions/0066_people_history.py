"""
The people you write to: with no page until there is something to say, when you last spoke, and keeping in touch

Revision ID: 0066
Revises: 0065
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import protect_user_rows, record_changes, run_sql_script, user_fk, user_id_column

revision: str = "0066"
down_revision: str | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTACTS, LOOKS, TOUCH = "contacts_made", "people_lookbacks", "keep_in_touch"
_CHECKS = {
    CONTACTS: {
        "address": "address = lower(address) AND length(address) BETWEEN 1 AND 320",
        "direction": (
            "CASE channel WHEN 'email' THEN direction IN ('sent', 'received') ELSE direction = 'met' END"
            " AND channel IN ('email', 'meeting')"
        ),
        "link": (
            "CASE channel WHEN 'email' THEN num_nonnulls(thread_id, email_id) = 2"
            " AND num_nonnulls(calendar_id, event_id, meeting) = 0"
            " ELSE num_nonnulls(thread_id, email_id) = 0 AND num_nonnulls(calendar_id, event_id, meeting) = 3 END"
        ),
    },
    LOOKS: {
        "counts": "emails >= 0 AND people >= 0 AND failures >= 0",
        "reached": "reached_at <= started_at",
        "problem": (
            "problem IN ('not_signed_in', 'sign_in_ended', 'client_refused', 'permission_missing', 'api_switched_off',"
            " 'refused_by_organization', 'rate_limited', 'unreachable', 'calendar_closed')"
        ),
    },
    TOUCH: {"every_days": "every_days BETWEEN 1 AND 730"},
}
_BACK = "people_back IS NULL OR (mail AND people_back IN ('none', 'three_months', 'year', 'everything'))"


def _checks(table: str) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(check, name=op.f(f"ck_{table}_{name}")) for name, check in _CHECKS[table].items()]


def _at(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _create_contacts() -> None:
    op.create_table(
        CONTACTS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        _at("at"),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        *(
            sa.Column(name, sa.Text(), nullable=True)
            for name in ("thread_id", "email_id", "calendar_id", "event_id", "meeting")
        ),
        *_checks(CONTACTS),
        user_fk(CONTACTS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{CONTACTS}")),
        sa.UniqueConstraint(
            "address", "account_id", "email_id", name=op.f(f"uq_{CONTACTS}_address_account_id_email_id")
        ),
        sa.UniqueConstraint("address", "meeting", "at", name=op.f(f"uq_{CONTACTS}_address_meeting_at")),
    )
    op.create_index(f"ix_{CONTACTS}_address_at", CONTACTS, ["address", "at"])


def _create_lookbacks() -> None:
    zero = sa.text("0")
    op.create_table(
        LOOKS,
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        user_id_column(),
        _at("started_at"),
        _at("reached_at"),
        sa.Column("exhausted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("emails", sa.Integer(), server_default=zero, nullable=False),
        sa.Column("people", sa.Integer(), server_default=zero, nullable=False),
        _at("next_at"),
        sa.Column("failures", sa.Integer(), server_default=zero, nullable=False),
        sa.Column("problem", sa.Text(), nullable=True),
        sa.Column("own_addresses", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False),
        *_checks(LOOKS),
        user_fk(LOOKS),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["connections.id"],
            name=op.f(f"fk_{LOOKS}_connection_id_connections"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("connection_id", name=op.f(f"pk_{LOOKS}")),
    )


def _create_keep_in_touch() -> None:
    op.create_table(
        TOUCH,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("every_days", sa.Integer(), nullable=False),
        _at("since"),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        *_checks(TOUCH),
        user_fk(TOUCH),
        sa.ForeignKeyConstraint(["person_id"], ["people.id"], name=op.f(f"fk_{TOUCH}_person_id_people")),
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], name=op.f(f"fk_{TOUCH}_item_id_items")),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TOUCH}")),
        sa.UniqueConstraint("person_id", name=op.f(f"uq_{TOUCH}_person_id")),
    )
    op.create_index(op.f(f"ix_{TOUCH}_item_id"), TOUCH, ["item_id"])


def upgrade() -> None:
    op.alter_column("people", "page_id", nullable=True)
    op.add_column("people", sa.Column("name_untrusted", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("contact_addresses", sa.Column("by_mail", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("emails", sa.Column("automatic", sa.Boolean(), server_default=sa.false(), nullable=False))
    guests = sa.Column("guests", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False)
    op.add_column("calendar_events", guests)
    op.add_column("connections", sa.Column("people_back", sa.Text(), nullable=True))
    op.create_check_constraint(op.f("ck_connections_people_back"), "connections", _BACK)
    _create_contacts()
    _create_lookbacks()
    _create_keep_in_touch()
    script = "".join(protect_user_rows(table) for table in (CONTACTS, LOOKS, TOUCH))
    run_sql_script(script + record_changes(TOUCH))


def _delete_people_without_a_page() -> None:
    """A page was what made a person before this."""
    of_theirs = "person_id IN (SELECT id FROM people WHERE page_id IS NULL)"
    tables = ("time_ranges", "opening_hours", "contact_addresses", "item_people", "people")
    # The command layer's trigger refuses a write outside a command, such as this one
    for table in tables:
        op.execute(f"ALTER TABLE {table} DISABLE TRIGGER record_change")
    op.execute(
        "DELETE FROM time_ranges USING opening_hours"
        f" WHERE opening_hours.id = time_ranges.opening_hours_id AND opening_hours.{of_theirs}"
    )
    for table in ("opening_hours", "contact_addresses", "item_people"):
        op.execute(f"DELETE FROM {table} WHERE {of_theirs}")
    op.execute("DELETE FROM people WHERE page_id IS NULL")
    for table in tables:
        op.execute(f"ALTER TABLE {table} ENABLE TRIGGER record_change")


def downgrade() -> None:
    for table in (TOUCH, LOOKS, CONTACTS):
        op.drop_table(table)
    op.drop_constraint(op.f("ck_connections_people_back"), "connections", type_="check")
    op.drop_column("connections", "people_back")
    op.drop_column("calendar_events", "guests")
    op.drop_column("emails", "automatic")
    op.drop_column("contact_addresses", "by_mail")
    op.drop_column("people", "name_untrusted")
    _delete_people_without_a_page()
    op.alter_column("people", "page_id", nullable=False)
