"""
The places items happen at, which `items.place_id` names, and the Google Maps key among the secrets

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "'oauth_token', 'api_key', 'website_login', 'card', 'bot_token', 'heartbeat_url', 'bucket_key', 'oauth_client'"
PLACE_CHECKS = {
    "source": "source IN ('typed', 'home', 'contact', 'google')",
    "text": "address = btrim(address) AND length(address) BETWEEN 1 AND 1000 AND length(name) BETWEEN 1 AND 500",
    "found": (
        "(source IN ('contact', 'google')) = (name IS NOT NULL)"
        " AND (name IS NULL) = (source_ref IS NULL) AND length(source_ref) BETWEEN 1 AND 1024"
    ),
    "untrusted": "untrusted = (source IN ('contact', 'google'))",
    "position": (
        "(latitude IS NULL) = (longitude IS NULL) AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180"
    ),
}


def _set_kinds(kinds: str) -> None:
    op.drop_constraint(op.f("ck_secrets_kind"), "secrets", type_="check")
    op.create_check_constraint(op.f("ck_secrets_kind"), "secrets", f"kind IN ({kinds})")


def upgrade() -> None:
    _set_kinds(f"{KINDS}, 'maps_key'")
    op.create_table(
        "places",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("latitude", sa.Double(), nullable=True),
        sa.Column("longitude", sa.Double(), nullable=True),
        sa.Column("source_ref", sa.Text(), nullable=True),
        sa.Column("untrusted", sa.Boolean(), nullable=False),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_places_{name}")) for name, check in PLACE_CHECKS.items()),
        user_fk("places"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_places")),
    )
    run_sql_script(protect_user_rows("places") + record_changes("places"))
    # Checked at the end, so an undo may take a place back with the item's change that named it
    op.create_foreign_key(
        op.f("fk_items_place_id_places"), "items", "places", ["place_id"], ["id"], deferrable=True, initially="DEFERRED"
    )
    op.create_index(op.f("ix_items_place_id"), "items", ["place_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_items_place_id"), table_name="items")
    op.drop_constraint(op.f("fk_items_place_id_places"), "items", type_="foreignkey")
    op.drop_table("places")
    op.execute("DELETE FROM secrets WHERE kind = 'maps_key'")
    _set_kinds(KINDS)
