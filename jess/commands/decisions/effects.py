"""
What an answer does: the command its kind runs and, for an approval's yes, the action it was raised with.

Both run in the answer's own change set, so an answer and its effect commit together, or neither does, and undoing
the answer undoes them with it (tech §2.7).
"""

from datetime import datetime
from typing import Any, Self

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import AnyAnswer, ApprovalKind, get_kind
from jess.commands.decisions.templates import ApproveAnswer, Template, expiry_answer
from jess.commands.decisions.views import DecisionState, card_view
from jess.commands.layer import COMMANDS, Command, CommandError, Done
from jess.db.models import Decision


class UnknownActionError(CommandError):
    code = "unknown_action"

    def __init__(self, name: str) -> None:
        super().__init__(f"No command is named {name}")


class ActionRef(BaseModel):
    """The exact command an approval's yes runs, as stored with the card."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    command: str
    arguments: dict[str, Any]

    @classmethod
    def of(cls, action: Command[Any]) -> Self:
        return cls(command=action.command, arguments=action.model_dump(mode="json"))

    def build(self) -> Command[Any]:
        if (command := COMMANDS.get(self.command)) is None:
            raise UnknownActionError(self.command)
        return command.model_validate(self.arguments)


async def run_answer(session: AsyncSession, row: Decision, answer: AnyAnswer, now: datetime) -> Done[Any] | None:
    """Run what the answer does, in the caller's change set: what the last command did, or None if none ran."""
    kind, card = get_kind(row.kind), card_view(row, now)
    commands: list[Command[Any]] = []
    if isinstance(kind, ApprovalKind) and row.action and isinstance(answer, ApproveAnswer) and answer.approved:
        commands.append(kind.approved(ActionRef.model_validate(row.action).build(), card, answer))
    if (command := kind.command(card, answer)) is not None:
        commands.append(command)
    done = None
    for command in commands:
        done = await command.apply(session)
    return done


async def close(session: AsyncSession, row: Decision, state: DecisionState, answer: AnyAnswer | None) -> None:
    """Close the card with its answer, if any: a new version, so an answer still on its way is refused."""
    await session.execute(
        update(Decision)
        .where(Decision.id == row.id)
        .values(
            state=state.value,
            answer=None if answer is None else answer.model_dump(mode="json"),
            answered_at=None if answer is None else row.expires_at if state is DecisionState.EXPIRED else func.now(),
            version=Decision.version + 1,
        )
    )
    await session.refresh(row)


async def leave_for_later(session: AsyncSession, row: Decision) -> None:
    """Open still, with no time to decide by. One left already stays as it is."""
    if row.decide_by is not None:
        later = update(Decision).where(Decision.id == row.id).values(decide_by=None, version=Decision.version + 1)
        await session.execute(later)
        await session.refresh(row)


async def expire(session: AsyncSession, row: Decision, now: datetime) -> None:
    """Mark a card past its expiry as expired: an approval or confirmation counts as no, and runs what no runs."""
    answer = expiry_answer(Template(row.template))
    if answer is not None:
        await run_answer(session, row, answer, now)
    await close(session, row, DecisionState.EXPIRED, answer)
