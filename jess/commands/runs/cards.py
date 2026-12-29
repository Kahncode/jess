"""
The cards a routine raises in the Inbox (tech §3.1; voice: Failures), and closing them once it works again.

Three kinds, each answered with Try it now, which runs the routine now (`routines.run_now`), or with a close:

- `runs.failed`: a failure that lasts, one card per signature, matter `runs.failed:<routine>:<signature>`.
- `runs.blocked`: what the routine needs is missing, matter `runs.blocked:<routine>`.
- `runs.needs_you`: a run said it needs you, matter `runs.needs_you:<routine>`.

Try it now says "Trying the invoice check now"; Stop reminding me on a failure says until when. Beside a failure in the
Inbox: since when it fails, how often it was tried, its next try and the technical reason (`failing`).
"""

from datetime import date, datetime
from typing import Any, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import Beside
from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView, database_now
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.runs.failing import failure_beside
from jess.commands.runs.registry import RoutineName
from jess.commands.runs.routines import EXAMPLE, RunRoutineNow, label
from jess.commands.settings import read_settings
from jess.db.models import Decision
from jess.db.notification_models import NotificationKind

FAILED = "runs.failed"
BLOCKED = "runs.blocked"
NEEDS_YOU = "runs.needs_you"
# Raised by `jess.commands.skills.asking`
SKILL_FAILING = "skills.failing"
type CardKind = Literal["runs.failed", "runs.blocked", "runs.needs_you", "skills.failing"]

TRY_NOW = "try_now"
STOP = "stop"
DONE = "done"
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_TITLE_LENGTH = 120
_LINE_LENGTH = 4000


def matter_key(kind: CardKind, routine: str, signature: str | None = None) -> str:
    return f"{kind}:{routine}" if signature is None else f"{kind}:{routine}:{signature}"


class RoutineCard(DecisionKind):
    template = Template.CHOOSE
    notifies = NotificationKind.FAILURE

    def depends_on(self, matter_key: str) -> str | None:
        return f"routine:{matter_key.split(':')[1]}"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if isinstance(answer, ChooseAnswer) and answer.option == TRY_NOW:
            return RunRoutineNow(name=card.matter_key.split(":")[1])
        return None  # stop reminding me, or done: closing the card is all

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        if isinstance(answer, ChooseAnswer) and answer.option == TRY_NOW:
            return f"Trying {await label(session, card.matter_key.split(':')[1], capital=False)} now"
        return None


class RoutineFailed(RoutineCard):
    name = FAILED
    undated = "Its routine has no next try to come before"

    def incident(self, card_id: UUID, material: str) -> str:  # noqa: ARG002
        """The first run that failed: `alerts` writes it before what changes from one day to the next."""
        return material.partition(":")[0]

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        if isinstance(answer, ChooseAnswer) and answer.option == STOP:
            return "I won't remind you about this until it works, or fails another way."
        return await super().said(session, card, answer)

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:
        _, routine, signature = card.matter_key.split(":", 2)
        return await failure_beside(session, routine, signature)


class RoutineBlocked(RoutineCard):
    name = BLOCKED
    undated = "It runs again once what is missing is there"


class RoutineNeedsYou(RoutineCard):
    name = NEEDS_YOU
    undated = "Nothing failed, and nothing is lost while it waits"
    notifies = NotificationKind.DECISION


for _kind in (RoutineFailed(), RoutineBlocked(), RoutineNeedsYou()):
    register_kind(_kind)


def payload(title: str, line: str | None, closing: Literal["stop", "done"] = STOP) -> ChoosePayload:
    """A routine's card: its title, its line, Try it now, and Stop reminding me or Done."""
    close_label = "Stop reminding me" if closing == STOP else "Done"
    options = [Option(key=TRY_NOW, label="Try it now"), Option(key=closing, label=close_label)]
    return ChoosePayload(title=title[:_TITLE_LENGTH], line=as_markdown(line), options=options)


def as_markdown(text: str | None) -> str | None:
    """A run's output as a card's Markdown line, which holds no HTML: a `<` is written as text."""
    text = (text or "").strip().replace("<", "&lt;")[:_LINE_LENGTH].strip()
    return text or None


async def home_zone(session: AsyncSession) -> ZoneInfo:
    return ZoneInfo((await read_settings(session)).home_time_zone or "UTC")


def day_words(at: date) -> str:
    """Such as "Mon 14/12"."""
    return f"{_DAYS[at.weekday()]} {at:%d/%m}"


async def day(session: AsyncSession, at: datetime) -> str:
    """The day, in the user's home time zone: "Mon 14/12"."""
    return day_words(at.astimezone(await home_zone(session)))


async def when(session: AsyncSession, at: datetime) -> str:
    """The time, in the user's home time zone, as `time_words` says it."""
    return time_words(at, await database_now(session), await home_zone(session))


def time_words(at: datetime, now: datetime, zone: ZoneInfo) -> str:
    """Today, "14:00"; another day, "Tue 15/12 14:00"."""
    local = at.astimezone(zone)
    if local.date() == now.astimezone(zone).date():
        return f"{local:%H:%M}"
    return f"{day_words(local)} {local:%H:%M}"


class CloseRoutineCards(Command[int]):
    """Close the routine's open cards of these kinds, but the one of `keep`: it works again. Its value: how many."""

    command = "routines.close_cards"
    routine: RoutineName
    kinds: tuple[CardKind, ...]
    # A matter key left open: the failure that goes on
    keep: str | None = None

    async def apply(self, session: AsyncSession) -> Done[int]:
        matters = [
            condition
            for kind in self.kinds
            for condition in (
                Decision.matter_key == matter_key(kind, self.routine),
                Decision.matter_key.startswith(f"{matter_key(kind, self.routine)}:", autoescape=True),
            )
        ]
        statement = select(Decision).where(Decision.state == DecisionState.OPEN, Decision.kind.in_(self.kinds))
        statement = statement.where(or_(*matters), Decision.matter_key != (self.keep or ""))
        rows = list((await session.execute(statement.with_for_update())).scalars())
        for row in rows:
            await close(session, row, DecisionState.DISMISSED, None)
        return Done(f"{await label(session, self.routine)} works again", len(rows))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        card = payload(f"{await label(session, EXAMPLE.name)} failed twice.", "I'll try again at 14:00.")
        key = matter_key(FAILED, EXAMPLE.name, "0" * 16)
        await execute(session, RaiseDecision(kind=FAILED, matter_key=key, payload=card), actor=Actor.JESS)
        return cls(routine=EXAMPLE.name, kinds=(FAILED,))
