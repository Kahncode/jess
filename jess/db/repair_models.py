"""
The scripts that broke, and what became of them (D171). Bookkeeping of the repairs, in no change set.

What a card's answer says is read from the card, so taking the answer back needs nothing here.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class ScriptRepair(Base):
    __tablename__ = "script_repairs"
    __table_args__ = (
        CheckConstraint("state IN ('mending', 'mended', 'stuck', 'ended')", name="state"),
        CheckConstraint("version ~ '^[0-9a-f]{40}$' AND digest ~ '^[0-9a-f]{64}$'", name="digests"),
        CheckConstraint("tries >= 0", name="tries"),
        CheckConstraint("state = 'stuck' OR decision_id IS NULL", name="card"),
        CheckConstraint("state = 'stuck' OR journal IS NULL", name="journal"),
        CheckConstraint("rule_id IS NULL OR given IS NOT NULL", name="rule"),
        Index("ix_script_repairs_script", "user_id", "script", "digest"),
        Index("ix_script_repairs_decision_id", "decision_id"),
        Index("ix_script_repairs_routine", "user_id", "routine"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    script: Mapped[str] = mapped_column(Text)
    # The version that broke, then the last one tried
    version: Mapped[str] = mapped_column(Text)
    # Of what it was given: the same work is known by it
    digest: Mapped[str] = mapped_column(Text)
    # `stuck`: the tries are over, and a card asks you. `ended`: given up without one, as at a spending limit
    state: Mapped[str] = mapped_column(Text)
    # While it is mended, the one under way
    tries: Mapped[int] = mapped_column(Integer, server_default="0")
    # The run whose work waits, or the one that mends a planning rule
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    # The routine whose work it was, by the name it runs as
    routine: Mapped[str | None] = mapped_column(Text)
    # The planning rule it is the script of. Not a key: you may remove the rule
    rule_id: Mapped[UUID | None] = mapped_column(Uuid)
    # What the rule was asked, to ask it again, and the version it `named` then: it may hold someone else's words, so no prompt has it
    given: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # What a script a run started had done, each call with its answer: tried again, it goes on from there. Someone else's
    # words may be in it too. None once it went to its end
    journal: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    decision_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("decisions.id"))
    created_at: Mapped[datetime] = created_at_column()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
