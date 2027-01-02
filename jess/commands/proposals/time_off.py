"""
What is still fine while you are off, proposed (features §7b, tech §3.11): nothing of it applies before your yes.

The card has the rules in code's words, and three days as the planner would make them. What you say of it makes a new
version of the card; a no leaves your time off as it was.
"""

import hashlib
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Self, override
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import ActionRef
from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.raising import approval
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.decisions.time_off import OffDay, TimeOffRulesBeside
from jess.commands.decisions.views import DecisionState, DecisionView, get_decision
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.own_events.saying import day_name
from jess.commands.proposals.asking import ChangedSinceAskedError
from jess.commands.scheduling import spans
from jess.commands.time_off.found import RULES_KIND
from jess.commands.time_off.off import Off
from jess.commands.time_off.rows import off_in
from jess.commands.time_off.rules import TimeOffRules
from jess.commands.time_off.saying import rule_facts
from jess.commands.time_off.understanding import routine_names
from jess.db.models import Decision
from jess.db.time_off_models import TimeOff

_WORDS = 2000


class NoSuchTimeOffError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such time off, or it is over")


class SeveralPeriodsError(CommandError):
    status = 422
    code = "several_periods"

    def __init__(self) -> None:
        super().__init__("These are on different days: describe each of them by itself")


class RuledPeriod(BaseModel):
    """A time off, and the rules it had when Jess asked."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    time_off_id: UUID
    was: TimeOffRules | None


class KeepTimeOffRules(Command[None]):
    """Your yes to the rules on the card, for the same days off in each space."""

    command = "time_off.keep_rules"
    only_yours = True
    periods: Annotated[tuple[RuledPeriod, ...], Field(min_length=1)]
    # The event's, by which the next time off like it finds these rules
    title: str
    words: Annotated[str, Field(max_length=_WORDS)]
    rules: TimeOffRules

    async def apply(self, session: AsyncSession) -> Done[None]:
        row, was = TimeOff, {each.time_off_id: each.was for each in self.periods}
        query = select(row.id, row.space_id, row.rules, row.confirmed).where(row.id.in_(was)).order_by(row.id)
        found = (await session.execute(query.with_for_update())).all()
        if len(found) != len(was) or any(confirmed_rules(each) != was[each.id] for each in found):
            raise ChangedSinceAskedError
        kept = {"rules": self.rules.model_dump(mode="json"), "description": self.words, "title": self.title}
        await session.execute(update(row).where(row.id.in_(was)).values(**kept, confirmed=True))
        spaces = {each.space_id for each in found}
        said = f"Set what is still fine while you're off {await off_in(session, spaces)}"
        return Done(said, None, space_id=next(iter(spaces)) if len(spaces) == 1 else None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.time_off.adding import RecordTimeOff  # noqa: PLC0415 - for the example alone

        added = await RecordTimeOff.example(session)
        await execute(session, added, actor=Actor.YOU)
        query = select(TimeOff.id).where(TimeOff.event_id == added.event_id)
        period = RuledPeriod(time_off_id=(await session.execute(query)).scalar_one(), was=None)
        allowed = {"starts": "19:00", "ends": "21:00", "longest_task": 30, "minutes_a_day": 90}
        rules = TimeOffRules.model_validate({"allowed": [allowed]})
        return cls(periods=(period,), title="Ski week", words="Small things in the evening", rules=rules)


def confirmed_rules(row: Any) -> TimeOffRules | None:  # noqa: ANN401 - a row of the table
    return TimeOffRules.model_validate(row.rules) if row.confirmed else None


@dataclass(frozen=True)
class SameDays:
    """The time off of one or several spaces on the same days."""

    periods: tuple[Off, ...]
    was: tuple[TimeOffRules | None, ...]
    zone: ZoneInfo

    @property
    def span(self) -> spans.Span:
        return spans.Span(self.periods[0].starts_at, self.periods[0].ends_at)

    @property
    def first(self) -> date:
        return self.span.starts_at.astimezone(self.zone).date()

    @property
    def last(self) -> date:
        return (self.span.ends_at - timedelta(microseconds=1)).astimezone(self.zone).date()

    @property
    def ids(self) -> list[UUID]:
        return [each.id for each in self.periods if each.id is not None]


class _About(BaseModel):
    """What code keeps with the card, for its words and what is beside it."""

    spaces: list[str]
    first: date
    last: date
    routines: dict[str, str] = {}
    # What of your words no rule says, as you wrote it
    left_out: list[str] = []
    last_time: bool = False
    days: list[OffDay] = []


class TimeOffRulesKind(ApprovalKind):
    name = RULES_KIND

    def describe(self, action: Command[Any]) -> ApprovePayload:
        return self.describe_for(action, None)

    @override
    def describe_for(self, action: Command[Any], about: dict[str, Any] | None) -> ApprovePayload:
        if not isinstance(action, KeepTimeOffRules):
            msg = f"{self.name} approves the rules of time off"
            raise TypeError(msg)
        facts, routines, when = [], {}, ""
        if about is not None:
            said = _About.model_validate(about)
            routines, when = said.routines, f", {day_name(said.first)} to {day_name(said.last)}"
            when = when if said.first != said.last else f" on {day_name(said.first)}"
            facts.append(Fact(label="Off in", value=" and ".join(said.spaces)[:200]))
            facts += (
                [Fact(label="From", value="The rules of your last time off like this one")] if said.last_time else []
            )
            left = " · ".join(f'"{each}"' for each in said.left_out)
            facts += [Fact(label="No rule says", value=left[:200], note="Tell me another way")] if left else []
        new = all(each.was is None for each in action.periods)
        return ApprovePayload(
            title=f"Use these rules while you're off{when}?",
            facts=[*facts, *rule_facts(action.rules, routines)],
            yes_label="Use these rules",
            no_label="Leave it fully off" if new else "Keep the rules it has",
        )

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> TimeOffRulesBeside | None:
        about = (await get_decision(session, card.id)).about
        if about is None:
            return None
        said = _About.model_validate(about)
        return TimeOffRulesBeside(spaces=said.spaces, first=said.first, last=said.last, days=said.days)


RULES = register_kind(TimeOffRulesKind())


@dataclass(frozen=True)
class Proposed:
    words: str
    rules: TimeOffRules
    days: Sequence[OffDay]
    left_out: Sequence[str] = ()
    last_time: bool = False


async def propose_time_off_rules(
    session: AsyncSession, same: SameDays, proposed: Proposed, now: datetime
) -> DecisionView | None:
    """The card, in the place of the one there is. None when these are its rules already, or you said no to these."""
    if all(was == proposed.rules for was in same.was):
        return None
    periods = tuple(RuledPeriod(time_off_id=i, was=was) for i, was in zip(same.ids, same.was, strict=True))
    title, words = same.periods[0].title, proposed.words[-_WORDS:]
    action = KeepTimeOffRules(periods=periods, title=title, words=words, rules=proposed.rules)
    about = _About(
        spaces=[each.space for each in same.periods],
        first=same.first,
        last=same.last,
        routines=await routine_names(session),
        left_out=list(proposed.left_out),
        last_time=proposed.last_time,
        days=list(proposed.days),
    )
    raised = approval(
        RULES,
        action,
        matter_key=matter_of(same.ids),
        decide_by=max(now, same.span.starts_at),
        expires_at=same.span.ends_at,
        again_after_yes=True,
        about=about.model_dump(mode="json"),
    )
    return (await execute(session, raised, actor=Actor.JESS)).value


def matter_of(ids: Collection[UUID]) -> str:
    return f"{RULES_KIND}:{hashlib.sha256(' '.join(sorted(map(str, ids))).encode()).hexdigest()}"


async def asked_now(session: AsyncSession, ids: Collection[UUID]) -> KeepTimeOffRules | None:
    """What the open card about these would keep: what you say next changes that."""
    query = select(Decision.action).where(
        Decision.matter_key == matter_of(ids), Decision.state == DecisionState.OPEN, Decision.kind == RULES_KIND
    )
    action = (await session.execute(query)).scalar_one_or_none()
    kept = ActionRef.model_validate(action).build() if action else None
    return kept if isinstance(kept, KeepTimeOffRules) else None
