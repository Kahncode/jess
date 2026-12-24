"""
How you get around: which way you go, and the time each takes beside the route

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import protect_user_rows, record_changes, run_sql_script, user_fk, user_id_column

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MODES = "('bike', 'transit', 'driving', 'walking', 'taxi')"
NUMBERS = ("city_radius_km", "city_mode_up_to_km", "walking_up_to_km", "taxi_pickup_minutes", "bike_parking_minutes")
CHECKS = {
    "modes": f"city_mode IN {MODES} AND away_mode IN {MODES}",
    "distances": (
        "city_radius_km BETWEEN 1 AND 100 AND city_mode_up_to_km BETWEEN 1 AND 100"
        " AND walking_up_to_km BETWEEN 0 AND 20"
    ),
    "buffers": "taxi_pickup_minutes BETWEEN 0 AND 120 AND bike_parking_minutes BETWEEN 0 AND 120",
}


def upgrade() -> None:
    op.create_table(
        "travel_rules",
        user_id_column(),
        sa.Column("city_mode", sa.Text(), nullable=False),
        sa.Column("away_mode", sa.Text(), nullable=False),
        *(sa.Column(name, sa.Integer(), nullable=False) for name in NUMBERS),
        *(sa.CheckConstraint(check, name=op.f(f"ck_travel_rules_{name}")) for name, check in CHECKS.items()),
        user_fk("travel_rules"),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_travel_rules")),
    )
    run_sql_script(protect_user_rows("travel_rules") + record_changes("travel_rules", key="user_id"))


def downgrade() -> None:
    op.drop_table("travel_rules")
