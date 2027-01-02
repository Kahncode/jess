"""
Measures of goals in use: where they start, how each is known, and what reads them

Revision ID: 0130
Revises: 0129
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from jess.migrations.user_data import protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0130"
down_revision: str | None = "0129"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MEASURES, READINGS, LOOKS, PROPOSALS = "measures", "measure_readings", "measure_looks", "measure_proposals"
CHECKS = {
    "unit": "unit = btrim(unit) AND length(unit) BETWEEN 1 AND 40",
    "target": "target <> 'NaN' AND start <> 'NaN' AND start <> target",
    "asked_every": (
        "(method = 'asked') = (asked_every IS NOT NULL) AND asked_every IN ('weekly', 'monthly', 'quarterly', 'yearly')"
    ),
    "script": (
        "CASE method WHEN 'script' THEN every_min IS NOT NULL AND every_min BETWEEN 15 AND 10080"
        " AND (page IS NULL) <> (tool_id IS NULL) AND (tool_id IS NULL) = (arguments IS NULL)"
        " ELSE every_min IS NULL AND page IS NULL AND tool_id IS NULL AND arguments IS NULL END"
    ),
}
READING_CHECKS = {"source": "source IN ('you', 'script')", "value": "value <> 'NaN'"}
MEASURE_FK = sa.schema.conv("fk_measure_readings_measure_id_measures")


def _columns() -> tuple[sa.Column, ...]:
    return (
        sa.Column("start", sa.Numeric()),
        sa.Column("asked_every", sa.Text()),
        sa.Column("page", sa.Text()),
        sa.Column("tool_id", sa.Uuid()),
        sa.Column("arguments", JSONB()),
        sa.Column("every_min", sa.Integer()),
        sa.Column("tainted", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def _create_looks() -> None:
    op.create_table(
        LOOKS,
        sa.Column("measure_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("made_for", sa.Text(), nullable=False),
        sa.Column("script", sa.Text()),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("next_at", sa.DateTime(timezone=True)),
        sa.Column("run_id", sa.Uuid()),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.Column("why", sa.Text()),
        sa.ForeignKeyConstraint(
            ["measure_id"], ["measures.id"], name=op.f(f"fk_{LOOKS}_measure_id_measures"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{LOOKS}_run_id_runs")),
        user_fk(LOOKS),
        sa.PrimaryKeyConstraint("measure_id", name=op.f(f"pk_{LOOKS}")),
    )
    op.create_table(
        PROPOSALS,
        sa.Column("item_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("tries", sa.Integer(), server_default="1", nullable=False),
        sa.ForeignKeyConstraint(
            ["item_id"], ["items.id"], name=op.f(f"fk_{PROPOSALS}_item_id_items"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{PROPOSALS}_run_id_runs")),
        user_fk(PROPOSALS),
        sa.PrimaryKeyConstraint("item_id", name=op.f(f"pk_{PROPOSALS}")),
    )
    run_sql_script(protect_user_rows(LOOKS) + protect_user_rows(PROPOSALS))


def upgrade() -> None:
    # No command wrote any yet
    op.execute(f"DELETE FROM {READINGS}")
    op.execute(f"DELETE FROM {MEASURES}")
    for column in _columns():
        op.add_column(MEASURES, column)
    op.alter_column(MEASURES, "target", nullable=False)
    for name, check in CHECKS.items():
        op.create_check_constraint(op.f(f"ck_{MEASURES}_{name}"), MEASURES, check)
    op.drop_index(op.f("ix_measures_item_id"), MEASURES)
    op.create_index("uq_measures_item_id", MEASURES, ["item_id"], unique=True)
    op.add_column(READINGS, sa.Column("source", sa.Text(), nullable=False))
    for name, check in READING_CHECKS.items():
        op.create_check_constraint(op.f(f"ck_{READINGS}_{name}"), READINGS, check)
    op.drop_constraint(MEASURE_FK, READINGS, type_="foreignkey")
    op.create_foreign_key(MEASURE_FK, READINGS, MEASURES, ["measure_id"], ["id"], ondelete="CASCADE")
    op.drop_index(op.f("ix_measure_readings_measure_id"), READINGS)
    op.create_index("ix_measure_readings_measure_id_read_at", READINGS, ["measure_id", "read_at"])
    _create_looks()


def downgrade() -> None:
    op.drop_table(PROPOSALS)
    op.drop_table(LOOKS)
    op.drop_index("ix_measure_readings_measure_id_read_at", READINGS)
    op.create_index(op.f("ix_measure_readings_measure_id"), READINGS, ["measure_id"])
    op.drop_constraint(MEASURE_FK, READINGS, type_="foreignkey")
    op.create_foreign_key(MEASURE_FK, READINGS, MEASURES, ["measure_id"], ["id"])
    for name in READING_CHECKS:
        op.drop_constraint(op.f(f"ck_{READINGS}_{name}"), READINGS, type_="check")
    op.drop_column(READINGS, "source")
    op.drop_index("uq_measures_item_id", MEASURES)
    op.create_index(op.f("ix_measures_item_id"), MEASURES, ["item_id"])
    for name in CHECKS:
        op.drop_constraint(op.f(f"ck_{MEASURES}_{name}"), MEASURES, type_="check")
    op.alter_column(MEASURES, "target", nullable=True)
    for column in reversed(_columns()):
        op.drop_column(MEASURES, column.name)
