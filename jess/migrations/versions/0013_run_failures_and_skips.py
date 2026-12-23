"""
Runs: failures grouped by signature, runs skipped or blocked, and running a routine now

A failed run keeps the signature of its error, which groups failures into one alert. A run is `skipped` when nothing
its routine reads changed since a run that worked (`sources_digest`), and `blocked` when what it needs is missing: both
have an output and an end, and no result. `routines.run_now_at` is when you last asked a routine to run now.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DIGEST = "~ '^[0-9a-f]{{{0}}}$'"
NEW_CHECKS = {
    "status": "status IN ('running', 'finished', 'interrupted', 'skipped', 'blocked')",
    "finished": (
        "(status = 'finished') = (result IS NOT NULL)"
        " AND (status IN ('finished', 'skipped', 'blocked')) = (output IS NOT NULL AND finished_at IS NOT NULL)"
    ),
    "signature": f"(result = 'failed') = (signature IS NOT NULL) AND signature {DIGEST.format(16)}",
    "sources_digest": f"sources_digest {DIGEST.format(64)}",
}
OLD_CHECKS = {
    "status": "status IN ('running', 'finished', 'interrupted')",
    "finished": "(status = 'finished') = (result IS NOT NULL AND output IS NOT NULL AND finished_at IS NOT NULL)",
}


def _replace_checks(checks: dict[str, str], dropped: Sequence[str]) -> None:
    for name in dropped:
        op.drop_constraint(op.f(f"ck_runs_{name}"), "runs", type_="check")
    for name, check in checks.items():
        op.create_check_constraint(op.f(f"ck_runs_{name}"), "runs", check)


def upgrade() -> None:
    op.add_column("runs", sa.Column("signature", sa.Text(), nullable=True))
    op.add_column("runs", sa.Column("sources_digest", sa.Text(), nullable=True))
    op.add_column("routines", sa.Column("run_now_at", sa.DateTime(timezone=True), nullable=True))
    _replace_checks(NEW_CHECKS, ["status", "finished"])


def downgrade() -> None:
    _replace_checks(OLD_CHECKS, ["status", "finished", "signature", "sources_digest"])
    op.drop_column("routines", "run_now_at")
    op.drop_column("runs", "sources_digest")
    op.drop_column("runs", "signature")
