"""
The journal of effects (tech §1.5): a line before each is made, and how it ended. Nothing takes a line back.

An effect waits while its yes can be undone, runs, and ends `done`, `failed` (it wasn't made), `uncertain` (nobody knows)
or `asked_again` (its target changed since your yes, or the yes got too old).
"""

import uuid
from collections.abc import Sequence
from datetime import timedelta
from typing import Any, Literal, Self
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.actions import EffectRef
from jess.commands.effects.deciding import Wanted
from jess.commands.effects.recipients.findings import CheckedAddress
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.db.effect_models import ApprovalGrant, EffectRow
from jess.db.user import require_user
from shared.effect_contract import Level


class EffectNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such effect")


class NotWaitingError(CommandError):
    """Its yes was undone, used or is too old: it isn't started."""

    code = "not_waiting"

    def __init__(self) -> None:
        super().__init__("Nothing approved waits here")


def _values(wanted: Wanted, checked: Sequence[CheckedAddress]) -> dict[str, Any]:
    ref, claim = EffectRef.of(wanted.effect), wanted.claim
    return {
        "action": ref.action,
        "arguments": ref.arguments,
        "connection": wanted.declared.connection,
        "digest": claim.digest,
        "title": wanted.effect.title(),
        "space_id": claim.space,
        "target": claim.target,
        "target_version": claim.version,
        "recipients": list(claim.recipients),
        "reaches_others": claim.reaches_others,
        "undoable": claim.undoable,
        "tainted": claim.tainted,
        "run_id": wanted.asker.run_id,
        "recipient_findings": [each.model_dump(mode="json") for each in checked],
    }


async def begin(  # noqa: PLR0913 - what the line keeps
    session: AsyncSession,
    wanted: Wanted,
    *,
    rule_id: UUID | None,
    level: Level | None,
    reasons: Sequence[str],
    checked: Sequence[CheckedAddress],
) -> UUID:
    """The line of an effect its run makes at once: by your rule, or because it answers your message."""
    effect_id, asker = uuid.uuid7(), wanted.asker
    # The same again in one run is one effect
    key = f"{asker.run_id or effect_id}:{wanted.claim.digest}"
    await session.execute(
        insert(EffectRow).values(
            id=effect_id,
            user_id=await require_user(session),
            key=key,
            state="running",
            allowed_by="message" if rule_id is None else "rule",
            message_id=asker.message_id if rule_id is None else None,
            rule_id=rule_id,
            level=(level or Level.TELL).value,
            reasons=list(reasons),
            fence_token=asker.fence_token,
            not_before=func.now(),
            started_at=func.now(),
            **_values(wanted, checked),
        )
    )
    return effect_id


async def wait(  # noqa: PLR0913 - as above
    session: AsyncSession,
    wanted: Wanted,
    *,
    grant: ApprovalGrant,
    hold: timedelta,
    reasons: Sequence[str],
    checked: Sequence[CheckedAddress],
) -> UUID:
    """The line of an effect you said yes to, until it is made."""
    effect_id = uuid.uuid7()
    await session.execute(
        insert(EffectRow).values(
            id=effect_id,
            user_id=await require_user(session),
            key=f"grant:{grant.id}",
            state="waiting",
            allowed_by="approval",
            decision_id=grant.decision_id,
            grant_id=grant.id,
            level=Level.TELL.value,
            reasons=list(reasons),
            not_before=func.now() + hold,
            **_values(wanted, checked),
        )
    )
    return effect_id


async def read_effect(session: AsyncSession, effect_id: UUID, *, lock: bool = False) -> EffectRow | None:
    """None: there is none, or the yes that made it was undone."""
    query = select(EffectRow).where(EffectRow.id == effect_id).execution_options(populate_existing=True)
    return (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()


class StartEffect(Command[None]):
    """What you said yes to starts, and uses the yes up: from now on it can't be undone."""

    command = "effects.start"
    final = True
    effect_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await read_effect(session, self.effect_id, lock=True)
        if row is None or row.state != "waiting":
            raise NotWaitingError
        unused = (
            update(ApprovalGrant)
            .where(ApprovalGrant.id == row.grant_id, ApprovalGrant.used_at.is_(None))
            .where(ApprovalGrant.expires_at > func.now())
            .values(used_at=func.now())
            .returning(ApprovalGrant.id)
        )
        if (await session.execute(unused)).first() is None:
            raise NotWaitingError
        values = {"state": "running", "started_at": func.now()}
        await session.execute(update(EffectRow).where(EffectRow.id == row.id).values(**values))
        return Done(f"Started: {row.title}", None, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.effects.examples import example_yes  # noqa: PLC0415 - examples use the commands

        return cls(effect_id=await example_yes(session))


type Ended = Literal["done", "failed", "uncertain", "asked_again"]
_SAID = {
    "done": "Done: {}",
    "failed": "Couldn't do it: {}",
    "uncertain": "I can't tell whether this was done: {}",
    "asked_again": "Not done, I ask again: {}",
}


class EndEffect(Command[EffectRow | None]):
    """How it ended, written once. Its value is None when it had ended already."""

    command = "effects.end"
    final = True
    apart = True
    effect_id: UUID
    state: Ended
    problem: str | None = None

    async def apply(self, session: AsyncSession) -> Done[EffectRow | None]:
        row = await read_effect(session, self.effect_id, lock=True)
        if row is None:
            raise EffectNotFoundError
        if row.state not in {"waiting", "running"}:
            return Done("Ended already", None)
        values = {"state": self.state, "problem": self.problem, "finished_at": func.now()}
        await session.execute(update(EffectRow).where(EffectRow.id == row.id).values(**values))
        said = _SAID[self.state].format(row.title) + (f". {self.problem}" if self.problem else "")
        return Done(said, row, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.effects.examples import example_yes  # noqa: PLC0415 - examples use the commands

        started = StartEffect(effect_id=await example_yes(session))
        await execute(session, started, actor=Actor.JESS)
        return cls(effect_id=started.effect_id, state="done")
