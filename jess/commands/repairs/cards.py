"""
The one card once 3 tries mended nothing (tech §4.6, D171): about the task, never the code.

Its matter says what waits: `scripts.stuck:<routine | rule | chat | work>:<its name or id>:<the repair>`.

- **Leave this one out:** the same work isn't done again. A planning rule is turned off.
- **Try again:** it goes on from what it had done (`kept.left_off`). Of a routine, that part alone runs again, in the same run of it. The
  rule is mended again, and in a chat a turn goes on with it (`jess.chat.instead`).
- **Pause**, for a routine: as in Automations.
"""

from typing import Any, Literal, override
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Actor, Command, execute
from jess.commands.repairs.kept import LEAVE_OUT, TRY_AGAIN
from jess.commands.runs.pausing import PauseRoutine
from jess.commands.runs.questions import BY_ITSELF
from jess.commands.runs.routines import label
from jess.commands.scheduling.rules import ChangeRule
from jess.db.decision_models import Decision
from jess.db.notification_models import NotificationKind

type Kind = Literal["routine", "rule", "chat", "work"]
KIND = "scripts.stuck"
PAUSE = "pause"
_TITLE_LENGTH = 120


class ScriptStuck(DecisionKind):
    name = KIND
    template = Template.CHOOSE
    undated = "What it was doing waits, and nothing is done twice meanwhile"
    notifies = NotificationKind.FAILURE

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        of, name, _ = _about(card.matter_key)
        match of, answer.option if isinstance(answer, ChooseAnswer) else None:
            case "routine", "pause":
                return PauseRoutine(name=name)
            case "rule", "leave_out":
                return ChangeRule(rule_id=UUID(name), is_on=False)
            case _:
                return None

    @override
    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        of, name, _ = _about(card.matter_key)
        option = answer.option if isinstance(answer, ChooseAnswer) else None
        if of == "routine" and option == TRY_AGAIN:
            return f"Trying that part of {await label(session, name, capital=False)} again now"
        if option == LEAVE_OUT and of != "rule":
            return "I leave this one out, and go on with the rest."
        if option == TRY_AGAIN and of == "work":
            return "I try again the next time it is needed."
        return None

    @override
    def depends_on(self, matter_key: str) -> str | None:
        of, name, _ = _about(matter_key)
        return f"routine:{name}" if of == "routine" else None


register_kind(ScriptStuck())
BY_ITSELF.add(KIND)


def _about(matter_key: str) -> tuple[str, str, UUID]:
    _, of, rest = matter_key.split(":", 2)
    name, _, repair_id = rest.rpartition(":")
    return of, name, UUID(repair_id)


async def raise_stuck(  # noqa: PLR0913 - what waits, and what is said of it
    session: AsyncSession,
    of: Kind,
    name: str,
    repair_id: UUID,
    title: str,
    *,
    does: str,
    item_id: UUID | None = None,
    part_id: UUID | None = None,
    reached: bool = False,
) -> UUID:
    """`does`: what the script does, in its own plain words. `reached`: it may have reached a service, where nobody can tell what it did. `part_id`: of a routine's run, the part it is. The card's id."""
    twice = "It may have sent something to a service already, and could send it again" if reached else _NOT_TWICE
    line = f"It is this part: {does.rstrip('.')}. I tried 3 times to mend how I do it. {twice}."
    options = [
        Option(key=LEAVE_OUT, label=_LEAVES.get(of, "Leave this one out")),
        Option(key=TRY_AGAIN, label="Try again"),
    ]
    options += [Option(key=PAUSE, label="Pause")] if of == "routine" else []
    about = {"chat_id": name} if of == "chat" else {"part_id": str(part_id)} if part_id else None
    raised = RaiseDecision(
        kind=KIND,
        matter_key=f"{KIND}:{of}:{name}:{repair_id}",
        payload=ChoosePayload(title=title[:_TITLE_LENGTH], line=_plain(line), options=options),
        item_id=item_id,
        about=about,
    )
    card = (await execute(session, raised, actor=Actor.JESS)).value
    assert card is not None  # noqa: S101 - each repair is a matter of its own
    return card.id


_NOT_TWICE = "Nothing is done twice"
_LEAVES = {"rule": "Plan without it"}


def _plain(line: str) -> str:
    return line.replace("<", "&lt;")


def to_try(card: Decision) -> tuple[str, str, UUID] | None:
    """What you said to try again that no command does: what waits, its id, and the repair. A part of a routine, a rule, or a chat's work."""
    if card.kind != KIND or (card.answer or {}).get("option") != TRY_AGAIN:
        return None
    of, name, repair_id = _about(card.matter_key)
    if of == "routine":
        return of, (card.about or {})["part_id"], repair_id
    return (of, name, repair_id) if of in {"rule", "chat"} else None
