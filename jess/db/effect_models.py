"""
Effects (tech §1.5, §2.4, §2.6): what Jess does outside its own database, what allowed it, and what you allow.

- `trust_rules`: what you let Jess do without a card, and what it always asks. Only you write one.
- `approval_grants`: your yes to one exact action, used once.
- `declines`: your plain no to an action on a target.
- `effects`: the journal: each effect, written down before it is made, why it was allowed, and what became of it.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

LEVELS = "('ask', 'tell', 'silent')"
NAMES = "length(connection) BETWEEN 1 AND 128 AND length(action) BETWEEN 1 AND 80"
TRUST_RULE_CHECKS = {
    "level": f"level IN {LEVELS} AND ceiling IN {LEVELS}",
    # Money asks, and deleting is told at least (D117)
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
    # By a run itself, under its token, or once you said yes to it
    "fence": "allowed_by <> 'message' OR (run_id IS NOT NULL AND fence_token IS NOT NULL)",
    "waits": "state <> 'waiting' OR allowed_by = 'approval'",
    "started": "(state = 'running') <= (started_at IS NOT NULL)",
    "ended": "(state IN ('waiting', 'running')) = (finished_at IS NULL)",
}


class TrustRuleRow(Base):
    __tablename__ = "trust_rules"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in TRUST_RULE_CHECKS.items()),
        UniqueConstraint(
            "user_id", "connection", "action", "space_id", "recipient", postgresql_nulls_not_distinct=True
        ),
        Index("ix_trust_rules_space_id", "space_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # As the vault names it, "google:<id>"
    connection: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    space_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("spaces.id"))
    # None: whoever it reaches, or nobody
    recipient: Mapped[str | None] = mapped_column(Text)
    level: Mapped[str] = mapped_column(Text)
    # As far as code lets this action go
    ceiling: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class ApprovalGrant(Base):
    __tablename__ = "approval_grants"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in GRANT_CHECKS.items()),
        # A card's yes counts once
        UniqueConstraint("decision_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    decision_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("decisions.id"))
    connection: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    # Of the exact action, with its target and the target's version
    digest: Mapped[str] = mapped_column(Text)
    target: Mapped[str] = mapped_column(Text)
    target_version: Mapped[str | None] = mapped_column(Text)
    # What its card said of the recipients (jess.commands.effects.recipients.findings)
    recipient_findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class Decline(Base):
    __tablename__ = "declines"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in DECLINE_CHECKS.items()),
        Index("ix_declines_target", "user_id", "connection", "action", "target"),
        Index("ix_declines_decision_id", "decision_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    decision_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("decisions.id"))
    connection: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    target: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class EffectRow(Base):
    __tablename__ = "effects"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in EFFECT_CHECKS.items()),
        # Never made twice: one that failed made nothing, so it may be tried again
        Index(
            "uq_effects_key",
            "user_id",
            "key",
            unique=True,
            postgresql_where=text("state NOT IN ('failed', 'asked_again')"),
        ),
        UniqueConstraint("grant_id"),
        Index("ix_effects_target", "user_id", "connection", "target"),
        Index("ix_effects_run_id", "run_id"),
        Index("ix_effects_decision_id", "decision_id"),
        Index("ix_effects_going", "state", postgresql_where=text("state IN ('waiting', 'running')")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Its idempotency key
    key: Mapped[str] = mapped_column(Text)
    connection: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    # What the action is made with, by its own schema
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Of the exact action, as its grant's
    digest: Mapped[str] = mapped_column(Text)
    # What it is, in a few words
    title: Mapped[str] = mapped_column(Text)
    # A plain tag, as a change set's: the space may be gone since
    space_id: Mapped[UUID] = mapped_column(Uuid)
    target: Mapped[str] = mapped_column(Text)
    target_version: Mapped[str | None] = mapped_column(Text)
    recipients: Mapped[list[str]] = mapped_column(ARRAY(Text))
    reaches_others: Mapped[bool] = mapped_column(Boolean)
    undoable: Mapped[bool] = mapped_column(Boolean)
    tainted: Mapped[bool] = mapped_column(Boolean)
    state: Mapped[str] = mapped_column(Text)
    # Why it was allowed: your message, your rule or your yes. None of the first two is a key: either may be gone since
    allowed_by: Mapped[str] = mapped_column(Text)
    message_id: Mapped[UUID | None] = mapped_column(Uuid)
    rule_id: Mapped[UUID | None] = mapped_column(Uuid)
    decision_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("decisions.id"))
    grant_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("approval_grants.id"))
    # Whether you are told of it, by the rule that allowed it. One you asked for or approved is told
    level: Mapped[str] = mapped_column(Text)
    # What the checks said of it, in code's words: the warnings you said yes to, or that the safety checker agreed
    reasons: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # What was found of its recipients, whether or not a card said it
    recipient_findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    # The run that wanted it, and its token when it made it itself
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    fence_token: Mapped[int | None] = mapped_column(Integer)
    # Undo is offered until then
    not_before: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What stopped it, in words
    problem: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
