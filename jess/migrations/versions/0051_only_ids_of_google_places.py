"""
Of a place from Google Maps, only its ID and your words are kept, and no position of any place (D103)

What was stored goes, and nothing is converted: Google's places, with what pointed to them, and what the history of
changes and the trips said of places.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import run_sql_script

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FOUND = (
    "(source = 'contact') = (name IS NOT NULL)"
    " AND (source IN ('contact', 'google')) = (source_ref IS NOT NULL) AND length(source_ref) BETWEEN 1 AND 1024"
)
UNTRUSTED = "untrusted = (source = 'contact')"
OLD_FOUND = (
    "(source IN ('contact', 'google')) = (name IS NOT NULL)"
    " AND (name IS NULL) = (source_ref IS NULL) AND length(source_ref) BETWEEN 1 AND 1024"
)
OLD_UNTRUSTED = "untrusted = (source IN ('contact', 'google'))"
POSITION = "(latitude IS NULL) = (longitude IS NULL) AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180"
_PLACE_IDS = ("origin_place_id", "destination_place_id")

_WRITTEN = ("items", "opening_hours", "time_ranges", "places", "travel_blocks")
_GOOGLE = "SELECT id FROM places WHERE source = 'google'"


def _switch(triggers: str) -> str:
    """Only commands may write these tables, by their triggers: off for as long as this takes."""
    return "".join(f"ALTER TABLE {table} {triggers} TRIGGER USER;" for table in _WRITTEN)


def _forget() -> None:
    hours = f"SELECT id FROM opening_hours WHERE place_id IN ({_GOOGLE})"
    run_sql_script(f"""
        {_switch("DISABLE")}
        UPDATE items SET place_id = NULL WHERE place_id IN ({_GOOGLE});
        DELETE FROM time_ranges WHERE opening_hours_id IN ({hours});
        DELETE FROM opening_hours WHERE place_id IN ({_GOOGLE});
        DELETE FROM places WHERE source = 'google';
        UPDATE travel_blocks SET origin = NULL, destination = NULL;
        DELETE FROM changes WHERE table_name IN ('places', 'travel_blocks');
        SET CONSTRAINTS ALL IMMEDIATE;
        {_switch("ENABLE")}
    """)


def _check(name: str, check: str) -> None:
    op.drop_constraint(op.f(f"ck_places_{name}"), "places", type_="check")
    op.create_check_constraint(op.f(f"ck_places_{name}"), "places", check)


def upgrade() -> None:
    _forget()
    _check("found", FOUND)
    _check("untrusted", UNTRUSTED)
    op.drop_constraint(op.f("ck_places_position"), "places", type_="check")
    for name in ("latitude", "longitude"):
        op.drop_column("places", name)
    for name in _PLACE_IDS:
        op.add_column("travel_blocks", sa.Column(name, sa.Uuid(), nullable=True))


def downgrade() -> None:
    _forget()
    for name in _PLACE_IDS:
        op.drop_column("travel_blocks", name)
    for name in ("latitude", "longitude"):
        op.add_column("places", sa.Column(name, sa.Double(), nullable=True))
    op.create_check_constraint(op.f("ck_places_position"), "places", POSITION)
    _check("untrusted", OLD_UNTRUSTED)
    _check("found", OLD_FOUND)
