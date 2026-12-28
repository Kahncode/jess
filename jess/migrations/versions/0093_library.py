"""
The script library: its files, their checks, what runs read, the changes that wait, and the runs of its scripts

Revision ID: 0093
Revises: 0092
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0093"
down_revision: str | None = "0092"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FILES, CHECKS, READS = "library_files", "library_checks", "library_reads"
DRAFTS, DRAFT_FILES = "library_drafts", "library_draft_files"
_BLOB = "~ '^[0-9a-f]{40}$'"
_NOT_SCRIPT = "kind <> 'script'"
# Before: a script is a routine's alone
_RULES_BEFORE = {
    "missed": f"({_NOT_SCRIPT} OR (status = 'missed') = (job_id IS NULL))"
    " AND (status = 'missed') = (decision_id IS NOT NULL)"
    " AND (status <> 'missed' OR late_for IS NOT NULL)",
    "of_routine": "trigger = 'answer' OR (kind = 'script' OR trigger IN ('wake', 'test_fire')) = (routine IS NOT NULL)",
    "script": f"{_NOT_SCRIPT} OR (trigger IN ('wake', 'test_fire') AND grants = '{{}}' AND lease_expires_at IS NULL)",
}
_RULES = {
    "missed": f"({_NOT_SCRIPT} OR script IS NOT NULL OR (status = 'missed') = (job_id IS NULL))"
    " AND (status = 'missed') = (decision_id IS NOT NULL)"
    " AND (status <> 'missed' OR late_for IS NOT NULL)",
    "of_routine": "trigger = 'answer' OR (kind = 'script' AND script IS NULL OR trigger IN ('wake', 'test_fire'))"
    " = (routine IS NOT NULL)",
    "script": f"{_NOT_SCRIPT} OR (trigger IN ('wake', 'test_fire') = (script IS NULL)"
    " AND grants = '{}' AND lease_expires_at IS NULL)",
    "of_library": "(script IS NULL) = (script_version IS NULL)"
    " AND (script IS NULL OR (kind = 'script' AND trigger = 'run' AND status IN ('finished', 'stopped')))"
    " AND script_version ~ '^[0-9a-f]{40}$'",
}


def _space(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], name=op.f(f"fk_{table}_space_id_spaces"))


def _check(table: str, name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}"))


def _create_library() -> None:
    op.create_table(
        FILES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("path", sa.Text(), nullable=False),
        *(sa.Column(name, sa.Text(), nullable=True) for name in ("in_use", "in_folder", "problem", "description")),
        *(sa.Column(name, postgresql.JSONB(none_as_null=True), nullable=True) for name in ("takes", "gives")),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        _check(FILES, "path", "length(path) BETWEEN 1 AND 200"),
        _check(FILES, "versions", f"in_use {_BLOB} AND in_folder {_BLOB}"),
        _check(FILES, "somewhere", "num_nonnulls(in_use, in_folder) > 0"),
        _check(FILES, "problem", "problem IS NULL OR in_use IS DISTINCT FROM in_folder"),
        _space(FILES),
        user_fk(FILES),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{FILES}")),
        sa.UniqueConstraint("user_id", "path", name=op.f(f"uq_{FILES}_user_id_path")),
    )
    op.create_table(
        CHECKS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        created_at_column(),
        _check(CHECKS, "digest", "digest ~ '^[0-9a-f]{64}$'"),
        user_fk(CHECKS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{CHECKS}")),
        sa.UniqueConstraint("user_id", "digest", name=op.f(f"uq_{CHECKS}_user_id_digest")),
    )
    op.create_table(
        READS,
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        user_id_column(),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("in_folder", sa.Text(), nullable=True),
        _check(READS, "version", f"version {_BLOB} AND in_folder {_BLOB}"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{READS}_run_id_runs")),
        user_fk(READS),
        sa.PrimaryKeyConstraint("run_id", "path", name=op.f(f"pk_{READS}")),
    )


def _create_drafts() -> None:
    op.create_table(
        DRAFTS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *(sa.Column(name, sa.Text(), nullable=False) for name in ("kind", "why", "different", "before", "after")),
        sa.Column("from_outside", sa.Boolean(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        created_at_column(),
        _check(DRAFTS, "kind", "kind IN ('script', 'skill')"),
        _check(
            DRAFTS,
            "said",
            "length(why) BETWEEN 1 AND 500 AND length(different) BETWEEN 1 AND 1000"
            " AND length(before) BETWEEN 1 AND 4000 AND length(after) BETWEEN 1 AND 4000",
        ),
        _space(DRAFTS),
        user_fk(DRAFTS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{DRAFTS}")),
    )
    op.create_table(
        DRAFT_FILES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("draft_id", sa.Uuid(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("made_on", sa.Text(), nullable=True),
        sa.Column("content", sa.Text(), nullable=True),
        _check(DRAFT_FILES, "made_on", f"made_on {_BLOB}"),
        _check(DRAFT_FILES, "path", "length(path) BETWEEN 1 AND 200"),
        sa.ForeignKeyConstraint(["draft_id"], [f"{DRAFTS}.id"], name=op.f(f"fk_{DRAFT_FILES}_draft_id_{DRAFTS}")),
        user_fk(DRAFT_FILES),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{DRAFT_FILES}")),
        sa.UniqueConstraint("draft_id", "path", name=op.f(f"uq_{DRAFT_FILES}_draft_id_path")),
    )
    op.create_index(op.f(f"ix_{DRAFT_FILES}_draft_id"), DRAFT_FILES, ["draft_id"])


def _rules_of_runs(rules: dict[str, str], *, instead_of: dict[str, str]) -> None:
    for name in instead_of:
        op.drop_constraint(op.f(f"ck_runs_{name}"), "runs", type_="check")
    for name, rule in rules.items():
        op.create_check_constraint(op.f(f"ck_runs_{name}"), "runs", rule)


def upgrade() -> None:
    _create_library()
    _create_drafts()
    run_sql_script("".join(protect_user_rows(each) for each in (FILES, CHECKS, READS, DRAFTS, DRAFT_FILES)))
    run_sql_script("".join(record_changes(each) for each in (FILES, DRAFTS, DRAFT_FILES)))
    op.add_column("runs", sa.Column("script", sa.Text(), nullable=True))
    op.add_column("runs", sa.Column("script_version", sa.Text(), nullable=True))
    _rules_of_runs(_RULES, instead_of=_RULES_BEFORE)
    op.create_index("ix_runs_script", "runs", ["user_id", "script"], postgresql_where=sa.text("script IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("ix_runs_script", table_name="runs")
    op.execute("DELETE FROM runs WHERE script IS NOT NULL")
    _rules_of_runs(_RULES_BEFORE, instead_of=_RULES)
    op.drop_column("runs", "script_version")
    op.drop_column("runs", "script")
    for table in (DRAFT_FILES, DRAFTS, READS, CHECKS, FILES):
        op.drop_table(table)
