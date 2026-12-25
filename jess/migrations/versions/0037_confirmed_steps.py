"""
The onboarding: a step you confirmed, whose data was there already

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-24
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _allow(*states: str) -> None:
    op.drop_constraint(op.f("ck_onboarding_marks_state"), "onboarding_marks", type_="check")
    listed = ", ".join(f"'{state}'" for state in states)
    op.create_check_constraint(op.f("ck_onboarding_marks_state"), "onboarding_marks", f"state IN ({listed})")


def upgrade() -> None:
    _allow("met", "skipped", "confirmed")


def downgrade() -> None:
    # A step confirmed was met. The command layer's trigger refuses a write outside a command, such as this one
    op.execute("ALTER TABLE onboarding_marks DISABLE TRIGGER record_change")
    op.execute("UPDATE onboarding_marks SET state = 'met' WHERE state = 'confirmed'")
    op.execute("ALTER TABLE onboarding_marks ENABLE TRIGGER record_change")
    _allow("met", "skipped")
