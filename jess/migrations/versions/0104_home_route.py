"""
Going out from home, and the search engines left alone by each route

Revision ID: 0104
Revises: 0103
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0104"
down_revision: str | None = "0103"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROUTES, RESTS = "home_routes", "engine_rests"
WHOLE = "turned_on_at IS NULL OR num_nulls(computer_address, computer_name, home_address, server_address) = 0"


def upgrade() -> None:
    op.create_table(
        ROUTES,
        user_id_column(),
        sa.Column("turned_on_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("computer_address", sa.Text(), nullable=True),
        sa.Column("computer_name", sa.Text(), nullable=True),
        sa.Column("home_address", sa.Text(), nullable=True),
        sa.Column("server_address", sa.Text(), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("suggested_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(WHOLE, name=op.f("ck_home_routes_whole")),
        user_fk(ROUTES),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_home_routes")),
    )
    run_sql_script(protect_user_rows(ROUTES))
    # An engine that refuses the server may answer your home: each rests by route
    op.add_column(RESTS, sa.Column("route", sa.Text(), server_default="direct", nullable=False))
    op.alter_column(RESTS, "route", server_default=None)
    op.create_check_constraint(op.f("ck_engine_rests_route"), RESTS, "route IN ('direct', 'home')")
    op.drop_constraint(op.f("pk_engine_rests"), RESTS, type_="primary")
    op.create_primary_key(op.f("pk_engine_rests"), RESTS, ["engine", "route"])


def downgrade() -> None:
    op.execute("DELETE FROM engine_rests WHERE route <> 'direct'")
    op.drop_constraint(op.f("pk_engine_rests"), RESTS, type_="primary")
    op.drop_column(RESTS, "route")
    op.create_primary_key(op.f("pk_engine_rests"), RESTS, ["engine"])
    op.drop_table(ROUTES)
