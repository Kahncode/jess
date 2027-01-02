"""
The security self-check's failures (tech §1.18), which the host updater reports at each run, with or without any.

What fails is one card, raised or changed only when the checks that fail change, never at each run. Its `material` is
those checks: closed by you, the card stays closed while the same ones fail. A check that passes closes it and empties
its `material`, so that the next failure asks again, whatever it is.

A check that couldn't be made is reported too, and the card says so: nothing was found wrong. Once made, if it fails,
that is another failure, which asks again.
"""

import hashlib
import json
from datetime import datetime
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView, database_now
from jess.commands.layer import Actor, Command, Done, execute, record_failure
from jess.commands.runs.cards import as_markdown
from jess.db.models import Decision
from jess.db.notification_models import NotificationKind

MATTER = "updates.self_check"
FIXED, LEAVE = "fixed", "leave"
# The `material` of a card whose failures are over
_PASSED = ""
# The card names the first ones: the command it gives shows them all
_NAMED, _NAMED_LENGTH = 5, 500


class SelfCheckFailed(DecisionKind):
    name = "updates.self_check"
    template = Template.CHOOSE
    notifies = NotificationKind.FAILURE

    def incident(self, card_id: UUID, material: str) -> str:
        """Other checks that fail are another incident, though the card is the same."""
        return f"{card_id}:{material}"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        if isinstance(answer, ChooseAnswer) and answer.option == FIXED:
            return "I'll tell you if the next check still fails."
        return "I won't remind you about this until it passes, or fails another way."


register_kind(SelfCheckFailed())


class FailedCheck(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    message: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    # False: the check couldn't be made, as when Docker didn't answer in time
    made: bool


class ReportedSelfCheck(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # Empty: it passes
    failures: Annotated[tuple[FailedCheck, ...], Field(max_length=100)]
    happened_at: AwareDatetime


async def _latest(session: AsyncSession) -> Decision | None:
    newest_first = (Decision.created_at.desc(), Decision.id.desc())
    statement = select(Decision).where(Decision.matter_key == MATTER).order_by(*newest_first).limit(1)
    return (await session.scalars(statement.with_for_update())).first()


class PassSelfCheck(Command[bool]):
    """The self-check passes: close its card, and let the next failure raise one. Its value: whether it failed."""

    command = "updates.pass_self_check"

    async def apply(self, session: AsyncSession) -> Done[bool]:
        summary, card = "The security self-check passes again", await _latest(session)
        if card is None or card.material == _PASSED:
            return Done(summary, value=False)
        if card.state == DecisionState.OPEN:
            await close(session, card, DecisionState.DISMISSED, None)
        await session.execute(update(Decision).where(Decision.id == card.id).values(material=_PASSED))
        return Done(summary, value=True)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        failure = FailedCheck(id="listeners", message="Jess listens on 0.0.0.0:8080.", made=True)
        await execute(session, _card((failure,), await database_now(session)), actor=Actor.JESS)
        return cls()


async def record_self_check(session: AsyncSession, result: ReportedSelfCheck) -> bool:
    """Record what the self-check found: False when it changes nothing."""
    if not result.failures:
        return (await execute(session, PassSelfCheck(), actor=Actor.SYSTEM)).value
    latest = await _latest(session)
    # You said it was fixed, and it isn't
    again = latest is not None and (latest.answer or {}).get("option") == FIXED
    raised = await execute(session, _card(result.failures, result.happened_at, again=again), actor=Actor.JESS)
    if raised.change_set_id is None:
        return False
    found = "\n".join(f"{failure.id}: {failure.message}" for failure in result.failures)
    failed = any(failure.made for failure in result.failures)
    summary = "The security self-check failed" if failed else "The security self-check couldn't be completed"
    await record_failure(session, actor=Actor.SYSTEM, summary=summary, failure=found)
    return True


def _material(failures: tuple[FailedCheck, ...]) -> str:
    return hashlib.sha256(json.dumps(sorted({(failure.id, failure.made) for failure in failures})).encode()).hexdigest()


def _counted(count: int, what: str) -> str:
    return f"A safety check of your server {what}" if count == 1 else f"{count} safety checks of your server {what}"


def _named(failures: list[FailedCheck]) -> str:
    named = [f"- {' '.join(failure.message.split())[:_NAMED_LENGTH]}" for failure in failures[:_NAMED]]
    if len(failures) > _NAMED:
        named.append(f"- And {len(failures) - _NAMED} more.")
    return "\n".join(named)


def _card(failures: tuple[FailedCheck, ...], at: datetime, *, again: bool = False) -> RaiseDecision:
    failed = [failure for failure in failures if failure.made]
    unmade = [failure for failure in failures if not failure.made]
    if failed:
        title = _counted(len(failed), "failed")
        line = (
            "Your server may be less protected than it should be. To see what to fix, run "
            f"`sudo jess doctor --security` on it.\n\n{_named(failed)}"
        )
        if unmade:
            line += f"\n\nThese couldn't be checked:\n\n{_named(unmade)}"
    else:
        title = _counted(len(unmade), "couldn't be made")
        line = (
            "I don't know yet whether anything is wrong. I'll check again at the next run. To check your server "
            f"now, run `sudo jess doctor --security` on it.\n\n{_named(unmade)}"
        )
    return RaiseDecision(
        kind=SelfCheckFailed.name,
        matter_key=MATTER,
        material=_material(failures),
        payload=ChoosePayload(
            title=title,
            line=as_markdown(line),
            options=[
                Option(key=FIXED, label="I fixed it"),
                Option(key=LEAVE, label="Leave it until it changes"),
            ],
        ),
        # Under Today, as any failure
        decide_by=at,
        again=again,
    )
