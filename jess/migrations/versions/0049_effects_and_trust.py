"""
Effects: what you allow, your yeses and noes, and the journal of what Jess does outside its own database

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-25
"""

from collections.abc import Mapping, Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEVELS = "('ask', 'tell', 'silent')"
NAMES = "length(connection) BETWEEN 1 AND 128 AND length(action) BETWEEN 1 AND 80"
RULE_CHECKS = {
    "level": f"level IN {LEVELS} AND ceiling IN {LEVELS}",
    "ceiling": "level = 'ask' OR ceiling = 'silent' OR (ceiling = 'tell' AND level = 'tell')",
    "names": f"{NAMES} AND length(recipient) BETWEEN 1 AND 320",
}
GRANT_CHECKS = {"digest": "digest ~ '^[0-9a-f]{64}$'", "names": NAMES}
DECLINE_CHECKS = {"names": f"{NAMES} AND length(target) BETWEEN 1 AND 1024"}
EFFECT_CHECKS = {
    "names": f"{NAMES} AND length(target) BETWEEN 1 AND 1024 AND digest ~ '^[0-9a-f]{{64}}$'",
    "state": "state IN ('waiting', 'running', 'done', 'failed', 'uncertain', 'asked_again')",
    "level": f"level IN {LEVELS}",
    "allowed_by": (
        "allowed_by IN ('message', 'rule', 'approval') AND (allowed_by = 'approval') = (grant_id IS NOT NULL)"
        " AND (allowed_by = 'approval') = (decision_id IS NOT NULL)"
        " AND (allowed_by = 'message') = (message_id IS NOT NULL) AND (allowed_by = 'rule') = (rule_id IS NOT NULL)"
    ),
    "fence": "allowed_by <> 'message' OR (run_id IS NOT NULL AND fence_token IS NOT NULL)",
    "waits": "state <> 'waiting' OR allowed_by = 'approval'",
    "started": "(state = 'running') <= (started_at IS NOT NULL)",
    "ended": "(state IN ('waiting', 'running')) = (finished_at IS NULL)",
}


def _column(name: str, kind: sa.types.TypeEngine | type[sa.types.TypeEngine], *, null: bool = False) -> sa.Column:
    return sa.Column(name, kind, nullable=null)


def _at(name: str, *, null: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=null)


def _table(name: str, *parts: sa.schema.SchemaItem, checks: Mapping[str, str]) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *parts,
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{name}_{rule}")) for rule, check in checks.items()),
        user_fk(name),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{name}")),
    )
    run_sql_script(protect_user_rows(name) + record_changes(name))


def _to(table: str, column: str, other: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{other}.id"], name=op.f(f"fk_{table}_{column}_{other}"))


def _trust_rules() -> None:
    _table(
        "trust_rules",
        _column("connection", sa.Text()),
        _column("action", sa.Text()),
        _column("space_id", sa.Uuid()),
        _column("recipient", sa.Text(), null=True),
        _column("level", sa.Text()),
        _column("ceiling", sa.Text()),
        _to("trust_rules", "space_id", "spaces"),
        sa.UniqueConstraint(
            "user_id",
            "connection",
            "action",
            "space_id",
            "recipient",
            name=op.f("uq_trust_rules_user_id_connection_action_space_id_recipient"),
            postgresql_nulls_not_distinct=True,
        ),
        checks=RULE_CHECKS,
    )
    op.create_index("ix_trust_rules_space_id", "trust_rules", ["space_id"])


def _answers() -> None:
    _table(
        "approval_grants",
        _column("decision_id", sa.Uuid()),
        _column("connection", sa.Text()),
        _column("action", sa.Text()),
        _column("digest", sa.Text()),
        _column("target", sa.Text()),
        _column("target_version", sa.Text(), null=True),
        _at("expires_at", null=False),
        _at("used_at"),
        _to("approval_grants", "decision_id", "decisions"),
        sa.UniqueConstraint("decision_id", name=op.f("uq_approval_grants_decision_id")),
        checks=GRANT_CHECKS,
    )
    _table(
        "declines",
        _column("decision_id", sa.Uuid()),
        _column("connection", sa.Text()),
        _column("action", sa.Text()),
        _column("target", sa.Text()),
        _to("declines", "decision_id", "decisions"),
        checks=DECLINE_CHECKS,
    )
    op.create_index("ix_declines_target", "declines", ["user_id", "connection", "action", "target"])
    op.create_index("ix_declines_decision_id", "declines", ["decision_id"])


def _journal() -> None:
    _table(
        "effects",
        *(_column(name, sa.Text()) for name in ("key", "connection", "action")),
        _column("arguments", JSONB()),
        _column("digest", sa.Text()),
        _column("title", sa.Text()),
        _column("space_id", sa.Uuid()),
        _column("target", sa.Text()),
        _column("target_version", sa.Text(), null=True),
        _column("recipients", ARRAY(sa.Text())),
        *(_column(name, sa.Boolean()) for name in ("reaches_others", "undoable", "tainted")),
        *(_column(name, sa.Text()) for name in ("state", "allowed_by")),
        *(_column(name, sa.Uuid(), null=True) for name in ("message_id", "rule_id", "decision_id", "grant_id")),
        _column("level", sa.Text()),
        _column("run_id", sa.Uuid(), null=True),
        _column("fence_token", sa.Integer(), null=True),
        _at("not_before", null=False),
        _at("started_at"),
        _at("finished_at"),
        _column("problem", sa.Text(), null=True),
        _to("effects", "decision_id", "decisions"),
        _to("effects", "grant_id", "approval_grants"),
        _to("effects", "run_id", "runs"),
        sa.UniqueConstraint("grant_id", name=op.f("uq_effects_grant_id")),
        checks=EFFECT_CHECKS,
    )
    op.create_index(
        "uq_effects_key",
        "effects",
        ["user_id", "key"],
        unique=True,
        postgresql_where=sa.text("state NOT IN ('failed', 'asked_again')"),
    )
    op.create_index("ix_effects_target", "effects", ["user_id", "connection", "target"])
    op.create_index("ix_effects_run_id", "effects", ["run_id"])
    op.create_index("ix_effects_decision_id", "effects", ["decision_id"])
    op.create_index(
        "ix_effects_going", "effects", ["state"], postgresql_where=sa.text("state IN ('waiting', 'running')")
    )


def upgrade() -> None:
    _trust_rules()
    _answers()
    _journal()


def downgrade() -> None:
    for table in ("effects", "declines", "approval_grants", "trust_rules"):
        op.drop_table(table)
