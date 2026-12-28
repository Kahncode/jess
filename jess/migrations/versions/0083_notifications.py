"""
What may interrupt you: each notification with what became of it, "Less of this", and what a device shows in the app

Revision ID: 0083
Revises: 0082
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

revision: str = "0083"
down_revision: str | None = "0082"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SENT, LESS, NOTICES = "notifications", "less_of_this", "app_notices"
KINDS = "'decision', 'failure', 'asked', 'check_in', 'session'"
STATES = "'held', 'sent', 'refused', 'settled'"
REASONS = (
    "'before_check_in', 'failed', 'asked', 'check_in', 'session', 'gathering', 'time_off', 'quiet_hours', "
    "'next_check_in', 'kind_off', 'less_of_this', 'daily_limit', 'told_at_check_in', 'no_device', 'settled'"
)
KIND_SETTINGS = ("notify_decisions", "notify_failures", "notify_asked", "notify_check_ins", "notify_sessions")
LIMIT = "ck_settings_notify_limit"

# The stream of the device reads what to show there (`jess.api.events`)
_EVENTS = f"""
    CREATE FUNCTION jess_record_app_notice() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, public, pg_temp AS $$
    BEGIN
        INSERT INTO events (user_id, tx, tables) VALUES (NEW.user_id, NEW.tx, ARRAY['{NOTICES}']);
        PERFORM pg_notify('jess_events', NEW.user_id::text);
        RETURN NULL;
    END $$;
    REVOKE EXECUTE ON FUNCTION jess_record_app_notice() FROM PUBLIC;
    CREATE TRIGGER record_event AFTER INSERT ON {NOTICES}
        FOR EACH ROW EXECUTE FUNCTION jess_record_app_notice();
"""


def _at(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _text(*names: str, nullable: bool = False) -> list[sa.Column]:
    return [sa.Column(name, sa.Text(), nullable=nullable) for name in names]


def _sessions(name: str) -> sa.Column:
    return sa.Column(name, postgresql.ARRAY(sa.Uuid()), server_default=sa.text("'{}'"), nullable=False)


def _create_notifications() -> None:
    op.create_table(
        SENT,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *_text("kind", "matter", "material", "title", "line", "opens", "state", "reason", "why"),
        *_text("sort", nullable=True),
        sa.Column("decision_id", sa.Uuid(), nullable=True),
        *(_at(name) for name in ("decide_by", "look_at", "sent_at")),
        _at("since", nullable=False),
        _sessions("devices"),
        _sessions("shown_on"),
        sa.Column("change_set_id", sa.Uuid(), nullable=True),
        created_at_column(),
        sa.CheckConstraint(f"kind IN ({KINDS})", name=op.f(f"ck_{SENT}_kind")),
        sa.CheckConstraint(f"state IN ({STATES})", name=op.f(f"ck_{SENT}_state")),
        sa.CheckConstraint(f"reason IN ({REASONS})", name=op.f(f"ck_{SENT}_reason")),
        sa.CheckConstraint("(state = 'held') = (look_at IS NOT NULL)", name=op.f(f"ck_{SENT}_held")),
        sa.CheckConstraint("(state = 'sent') = (sent_at IS NOT NULL)", name=op.f(f"ck_{SENT}_sent")),
        user_fk(SENT),
        sa.ForeignKeyConstraint(
            ["decision_id"], ["decisions.id"], name=op.f(f"fk_{SENT}_decision_id_decisions"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["change_set_id"], ["change_sets.id"], name=op.f(f"fk_{SENT}_change_set_id_change_sets")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{SENT}")),
        sa.UniqueConstraint("user_id", "matter", "material", name=op.f(f"uq_{SENT}_user_id_matter_material")),
    )
    op.create_index(op.f(f"ix_{SENT}_look_at"), SENT, ["look_at"], postgresql_where=sa.text("state = 'held'"))
    op.create_index(op.f(f"ix_{SENT}_decision_id"), SENT, ["decision_id"])
    op.create_index(op.f(f"ix_{SENT}_change_set_id"), SENT, ["change_set_id"])


def _create_less() -> None:
    op.create_table(
        LESS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *_text("sort", "name"),
        created_at_column(),
        user_fk(LESS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{LESS}")),
        sa.UniqueConstraint("user_id", "sort", name=op.f(f"uq_{LESS}_user_id_sort")),
    )


def _create_notices() -> None:
    op.create_table(
        NOTICES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("tx", sa.BigInteger(), server_default=sa.text("pg_current_xact_id()::text::bigint"), nullable=False),
        *_text("title", "body", "opens"),
        created_at_column(),
        user_fk(NOTICES),
        sa.ForeignKeyConstraint(
            ["session_id"], ["sessions.id"], name=op.f(f"fk_{NOTICES}_session_id_sessions"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{NOTICES}")),
    )
    op.create_index(op.f(f"ix_{NOTICES}_session_id_tx"), NOTICES, ["session_id", "tx"])


def upgrade() -> None:
    _create_notifications()
    _create_less()
    _create_notices()
    for name in KIND_SETTINGS:
        op.add_column("settings", sa.Column(name, sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column("settings", sa.Column("notify_limit", sa.Integer(), nullable=True))
    op.create_check_constraint(op.f(LIMIT), "settings", "notify_limit BETWEEN 1 AND 100")
    op.add_column("sessions", sa.Column("hide_details", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("sessions", _at("in_front_until"))
    protected = "".join(protect_user_rows(table) for table in (SENT, LESS, NOTICES))
    run_sql_script(protected + record_changes(LESS) + _EVENTS)


def downgrade() -> None:
    op.drop_column("sessions", "in_front_until")
    op.drop_column("sessions", "hide_details")
    op.drop_constraint(op.f(LIMIT), "settings", type_="check")
    for name in ("notify_limit", *KIND_SETTINGS):
        op.drop_column("settings", name)
    for table in (NOTICES, LESS, SENT):
        op.drop_table(table)
    op.execute("DROP FUNCTION jess_record_app_notice()")
