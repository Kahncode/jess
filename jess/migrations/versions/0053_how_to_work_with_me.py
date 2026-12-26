"""
How to work with me: its two headings, for you and for a space, beside the soul file

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import run_sql_script

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCS, REVISIONS = "agreement_docs", "agreement_revisions"
WORKING = "kind = 'working' OR (space_id IS NULL AND judging = '')"
DOC_BODY = "length(body) + length(judging) <= CASE kind WHEN 'soul' THEN 2000 ELSE 4000 END"
REVISION_BODY = "length(body) + length(judging) <= 4000"


def _check(table: str, name: str, check: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, check)


def upgrade() -> None:
    op.add_column(DOCS, sa.Column("space_id", sa.Uuid(), nullable=True))
    for table in (DOCS, REVISIONS):
        op.add_column(table, sa.Column("judging", sa.Text(), server_default="", nullable=False))
    op.create_foreign_key(op.f("fk_agreement_docs_space_id_spaces"), DOCS, "spaces", ["space_id"], ["id"])
    op.create_index(op.f("ix_agreement_docs_space_id"), DOCS, ["space_id"])
    op.drop_constraint(op.f("uq_agreement_docs_user_id_kind"), DOCS, type_="unique")
    op.create_unique_constraint(
        op.f("uq_agreement_docs_user_id_kind_space_id"),
        DOCS,
        ["user_id", "kind", "space_id"],
        postgresql_nulls_not_distinct=True,
    )
    _check(DOCS, "kind", "kind IN ('soul', 'working')")
    _check(DOCS, "body", DOC_BODY)
    op.create_check_constraint(op.f("ck_agreement_docs_working"), DOCS, WORKING)
    _check(REVISIONS, "body", REVISION_BODY)


def _forget() -> None:
    """Only commands may write these tables, by their triggers: off for as long as this takes."""
    off, on = (
        "".join(f"ALTER TABLE {table} {switch} TRIGGER USER;" for table in (DOCS, REVISIONS))
        for switch in ("DISABLE", "ENABLE")
    )
    run_sql_script(f"""
        {off}
        DELETE FROM {REVISIONS} WHERE doc_id IN (SELECT id FROM {DOCS} WHERE kind = 'working');
        DELETE FROM {DOCS} WHERE kind = 'working';
        SET CONSTRAINTS ALL IMMEDIATE;
        {on}
    """)


def downgrade() -> None:
    _forget()
    op.drop_constraint(op.f("ck_agreement_docs_working"), DOCS, type_="check")
    for table in (DOCS, REVISIONS):
        _check(table, "body", "length(body) <= 2000")
    _check(DOCS, "kind", "kind IN ('soul')")
    op.drop_constraint(op.f("uq_agreement_docs_user_id_kind_space_id"), DOCS, type_="unique")
    op.create_unique_constraint(op.f("uq_agreement_docs_user_id_kind"), DOCS, ["user_id", "kind"])
    op.drop_column(DOCS, "space_id")
    for table in (DOCS, REVISIONS):
        op.drop_column(table, "judging")
