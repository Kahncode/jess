"""
"Make this a script?", or a skill: the question under a reply, the second time you asked for the same (D161, D170).

It says what would be different, with one example, and never shows code. Yes starts a turn that writes it, in the chat
where it was done. Not this one is final for the task (`noting`), and there is no "always".
"""

from datetime import datetime
from typing import Any, override
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Command
from jess.commands.runs.questions import BY_ITSELF
from jess.db.decision_models import Decision

KIND = "chats.keep_how"
# What you said yes to, by the form it is kept in (`same_task.Form`)
_WRITES = {
    "script": "a script",
    "script_with_skill": "a script, with a short skill for the part that needs judgment",
    "skill": "a skill",
}


class KeepHow(DecisionKind):
    name = KIND
    template = Template.CONFIRM
    undated = "The task is done: this only changes the next time"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    @override
    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        yes = isinstance(answer, ConfirmAnswer) and answer.confirmed
        return "I write it now" if yes else "I go on as before, and don't ask again for this one"


register_kind(KeepHow())
BY_ITSELF.add(KIND)


def offer(chat_id: UUID, task_id: UUID, *, form: str, since: datetime, said: tuple[str, str, str]) -> RaiseDecision:
    """`said`: what would be different, then before and after."""
    different, before, after = (each.replace("<", "&lt;") for each in said)
    last = f"{{{{date:{since.date().isoformat()}}}}}"
    line = f"You asked for the same on {last}. {different}\n\nNow: {before}\n\nThen: {after}"
    title = "Make this a skill?" if form == "skill" else "Make this a script?"
    payload = ConfirmPayload(title=title, line=line, yes_label="Yes", no_label="Not this one")
    return RaiseDecision(
        kind=KIND, matter_key=f"{KIND}:{task_id}", payload=payload, about={"chat_id": str(chat_id), "form": form}
    )


def to_write(card: Decision) -> tuple[UUID, str] | None:
    """The chat you said yes in, and what to write. None: another card, or no yes."""
    if card.kind != KIND or not (card.answer or {}).get("confirmed") or card.about is None:
        return None
    return UUID(card.about["chat_id"]), _WRITES[card.about["form"]]
