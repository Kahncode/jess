"""
The weekly tidying of the brain: the facts that contradict each other, and each page as it was last looked at

Revision ID: 0089
Revises: 0088
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import protect_user_rows, record_changes, run_sql_script, user_fk, user_id_column

revision: str = "0089"
down_revision: str | None = "0088"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONFLICTS, TIDIED = "fact_conflicts", "tidied_pages"
# Bookkeeping, but for who a passage is about once two people become one: Undo parts them again
JOINED = """
    CREATE TRIGGER record_join AFTER UPDATE OF person_id ON source_segments
        FOR EACH ROW WHEN (OLD.person_id <> NEW.person_id) EXECUTE FUNCTION jess_record_change('id');
"""
FACTS = "one ~ '^[0-9a-f]{64}$' AND other ~ '^[0-9a-f]{64}$' AND one <> other"


def _page_fk(table: str, ondelete: str | None = None) -> sa.ForeignKeyConstraint:
    name = op.f(f"fk_{table}_page_id_brain_pages")
    return sa.ForeignKeyConstraint(["page_id"], ["brain_pages.id"], name=name, ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        CONFLICTS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("page_id", sa.Uuid(), nullable=False),
        sa.Column("one", sa.Text(), nullable=False),
        sa.Column("other", sa.Text(), nullable=False),
        sa.Column("settled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint(FACTS, name=op.f(f"ck_{CONFLICTS}_facts")),
        _page_fk(CONFLICTS),
        user_fk(CONFLICTS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{CONFLICTS}")),
        sa.UniqueConstraint("page_id", "one", "other", name=op.f(f"uq_{CONFLICTS}_page_id_one_other")),
    )
    op.create_table(
        TIDIED,
        sa.Column("page_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name=op.f(f"ck_{TIDIED}_digest")),
        _page_fk(TIDIED, ondelete="CASCADE"),
        user_fk(TIDIED),
        sa.PrimaryKeyConstraint("page_id", name=op.f(f"pk_{TIDIED}")),
    )
    run_sql_script(protect_user_rows(CONFLICTS) + record_changes(CONFLICTS) + protect_user_rows(TIDIED) + JOINED)


def downgrade() -> None:
    op.execute("DROP TRIGGER record_join ON source_segments")
    op.drop_table(TIDIED)
    op.drop_table(CONFLICTS)
