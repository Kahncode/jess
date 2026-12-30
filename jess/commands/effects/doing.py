"""
Making an effect, once (tech §1.5): a line in the journal, committed first, then the action, then how it ended.

A run makes at once what the decision lets it (`act`). What you said yes to is made by a job, once Undo is no longer
offered (`carry_out`): it reads the target again, and asks again when it isn't as you approved it. Whatever stops an
effect once it may have reached its service leaves it `uncertain`. Nothing here ever tries one again.
"""

import asyncio
from dataclasses import dataclass, replace
from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.templates import Fact
from jess.commands.decisions.views import DecisionView, database_now
from jess.commands.effects.actions import Doing, Effect, EffectFailedError, TargetState
from jess.commands.effects.approving import ApproveEffect, asked_of
from jess.commands.effects.cards import ask
from jess.commands.effects.checker import look
from jess.commands.effects.checking import Answers, answers_to, questions_of, said_of
from jess.commands.effects.deciding import Wanted, rules_of
from jess.commands.effects.journal import EndEffect, NotWaitingError, StartEffect, read_effect
from jess.commands.effects.looking import is_there, look_for
from jess.commands.effects.recipients.findings import first_large
from jess.commands.effects.requesting import Requested, RequestEffect
from jess.commands.effects.uncertain import ask_what_happened
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.secrets.calling import Sent
from jess.commands.secrets.client import SecretsClient
from jess.db.effect_models import ApprovalGrant
from jess.db.fencing import RunStoppedError
from jess.jobs import Work, defer, defer_at, long_job
from jess.settings import get_settings
from shared.core.logging import get_logger
from shared.effect_contract import Claim, Grant, TrustRules

type State = Literal["done", "failed", "uncertain"]
_VALUE = 200


@dataclass(frozen=True)
class Acted:
    """What became of an effect a run wanted: how it ended, or the card that asks you."""

    state: Literal["done", "failed", "uncertain", "asked", "waiting", "running"]
    title: str
    problem: str | None = None
    card: DecisionView | None = None


async def act(work: Work, client: SecretsClient, effect: Effect) -> Acted:
    """
    For a run, with its own `work`, which lets `RequestEffect` through, and `client`: make it, or ask you.

    Raises `DeclinedError` when you said no to it.
    """
    user_id = _user(work)
    target = await effect.read_target(Doing(work, client, user_id, ""))
    effect = effect.for_target(target)
    asked = await _request(work, RequestEffect.of(effect, target))
    answers = None
    if asked.questions is not None:
        answers = await answers_to(work, client, asked.questions)
        asked = await _request(work, RequestEffect.of(effect, target, answers=answers))
    if asked.question is not None:
        opinion = await look(work, client, asked.question)
        asked = await _request(work, RequestEffect.of(effect, target, opinion, answers))
    if asked.already is not None:
        return Acted(asked.already, effect.title())
    if asked.effect_id is None or asked.claim is None:
        return Acted("asked", effect.title(), card=asked.card)
    doing = Doing(work, client, user_id, str(asked.effect_id), asked.claim.version)
    state, problem = await _make(effect, doing, asked.effect_id, asked.claim, None)
    return Acted(state, effect.title(), problem)


async def _request(work: Work, request: RequestEffect) -> Requested:
    async with work.transaction() as session:
        return (await execute(session, request, actor=Actor.JESS)).value


async def _make(
    effect: Effect, doing: Doing, effect_id: UUID, claim: Claim, grant: Grant | None
) -> tuple[State, str | None]:
    """Make it, and write down how it ended, also when the run or this process is stopped meanwhile."""
    outside, sent = doing.work.outside_run(), Sent()
    async with outside.transaction() as session:
        began = await database_now(session)
    try:
        await _tell_secrets(outside, doing.client.outside_run(), doing.user_id, grant)
        await effect.perform(replace(doing, client=doing.client.for_effect(claim, sent)))
    except RunStoppedError, asyncio.CancelledError:
        await _stopped(outside, effect, effect_id, maybe=sent.maybe)
        raise
    except Exception as error:  # noqa: BLE001 - whatever it is, what it left behind decides
        state: State = "uncertain" if sent.maybe and not isinstance(error, EffectFailedError) else "failed"
        problem = _problem(error, effect_id)
        plain = replace(doing, work=outside, client=doing.client.outside_run())
        try:
            found = state == "uncertain" and await is_there(effect, plain, began)
        except asyncio.CancelledError:
            await _stopped(outside, effect, effect_id, maybe=True)
            raise
        if not found:
            await _end(outside, effect_id, state, problem)
            return state, problem
    await _end(outside, effect_id, "done", None)
    return "done", None


async def _stopped(work: Work, effect: Effect, effect_id: UUID, *, maybe: bool) -> None:
    """What can be looked for is, by a job: this run or process has no time left."""
    if not (maybe and effect.can_look):
        await _end(work, effect_id, "uncertain" if maybe else "failed", "It was stopped")
        return

    async def later() -> None:
        async with work.transaction() as session:
            await defer(session, look_for, effect_id=str(effect_id))

    await asyncio.shield(asyncio.create_task(later()))


def _problem(error: Exception, effect_id: UUID) -> str:
    """What stopped it, in words. A bug's own go in the log only."""
    if isinstance(error, CommandError):
        return str(error)
    get_logger().error("An effect failed", effect=str(effect_id), exc_info=error)
    return "I hit a bug of mine. Its details are in my log"


async def _tell_secrets(work: Work, client: SecretsClient, user_id: UUID, grant: Grant | None) -> None:
    """What you allowed, as it is now: `secrets` checks each write against its own copy."""
    async with work.transaction() as session:
        rules = list((await rules_of(session)).values())
    await client.keep_rules(TrustRules(user=user_id, rules=rules))
    if grant is not None:
        await client.keep_grant(grant)


async def _end(work: Work, effect_id: UUID, state: State, problem: str | None) -> None:
    """In a task of its own: a cancel of what made the effect doesn't cut its record short."""
    await asyncio.shield(asyncio.create_task(_write_end(work, effect_id, state, problem)))


async def _write_end(work: Work, effect_id: UUID, state: State, problem: str | None) -> None:
    async with work.transaction() as session:
        await end(session, effect_id, state, problem)


async def end(session: AsyncSession, effect_id: UUID, state: State, problem: str | None) -> None:
    ended = await execute(session, EndEffect(effect_id=effect_id, state=state, problem=problem), actor=Actor.JESS)
    if ended.value is not None and state == "uncertain":
        await ask_what_happened(session, ended.value)


@long_job(name="effects.carry_out")
async def carry_out(work: Work, effect_id: str) -> None:
    """Make what you said yes to, unless you took it back."""
    client = SecretsClient(get_settings().secrets)
    try:
        await make_approved(work, client, UUID(effect_id))
    finally:
        await client.close()


async def make_approved(work: Work, client: SecretsClient, effect_id: UUID) -> None:
    async with work.transaction() as session:
        row = await read_effect(session, effect_id)
        if row is None or row.state != "waiting" or row.decision_id is None:
            return
        now = await database_now(session)
        if row.not_before > now:
            await defer_at(session, row.not_before, carry_out, effect_id=str(effect_id))
            return
        asked = await asked_of(session, row.decision_id)
        claim = asked.wanted().claim.model_copy(update={"grant": row.grant_id})
        grant = _as_grant(await session.get_one(ApprovalGrant, row.grant_id), claim)
    user_id = _user(work)
    try:
        effect = asked.effect.build()
        target = await effect.read_target(Doing(work, client, user_id, ""))
    except Exception as error:  # noqa: BLE001 - nothing left yet, and nothing else would end it
        await _end(work, effect_id, "failed", _problem(error, effect_id))
        return
    stale = _version(target) != grant.version or grant.expires_at <= now
    if (stale or asked.to_usual) and await _asked_again(work, client, effect_id, asked, target, stale=stale):
        return
    try:
        async with work.transaction() as session:
            await execute(session, StartEffect(effect_id=effect_id), actor=Actor.JESS)
    except NotWaitingError:
        return  # taken back meanwhile
    doing = Doing(work, client, user_id, str(effect_id), grant.version)
    await _make(effect, doing, effect_id, claim, grant)


async def _asked_again(  # noqa: PLR0913 - what was approved, and how it is now
    work: Work, client: SecretsClient, effect_id: UUID, asked: ApproveEffect, target: TargetState | None, *, stale: bool
) -> bool:
    """
    Check it once more, as it is now, and ask again if need be. `stale`: always.

    What goes to the usual address instead is another action: it asks only for what its card didn't say.
    """
    wanted = _as_now(asked, target)
    async with work.transaction() as session:
        questions = await questions_of(session, wanted)
    answers = await answers_to(work, client, questions)
    async with work.transaction() as session:
        said = await said_of(session, wanted, answers)
        new = first_large(said.checked) is not None or not set(said.warnings) <= set(asked.warnings)
        if stale or new:
            await execute(session, AskAgain(effect_id=effect_id, target=target, answers=answers), actor=Actor.JESS)
        return stale or new


class AskAgain(Command[DecisionView | None]):
    """Your yes was for something that isn't so any more, or is too old: nothing is done, and a new card says why."""

    command = "effects.ask_again"
    final = True
    effect_id: UUID
    # As it is now
    target: TargetState | None = None
    # What was asked of its text and its recipients, as it is now
    answers: Answers | None = None

    async def apply(self, session: AsyncSession) -> Done[DecisionView | None]:
        row = await read_effect(session, self.effect_id, lock=True)
        if row is None or row.state != "waiting" or row.decision_id is None:
            raise NotWaitingError
        await EndEffect(effect_id=row.id, state="asked_again", problem=_WHY).apply(session)
        asked = await asked_of(session, row.decision_id)
        wanted, changed = _as_now(asked, self.target), _changed(asked, self.target)
        # Also of what it reaches only now, as an event that has guests since
        said = await said_of(session, wanted, self.answers)
        raised = await ask(session, wanted, said, doubt=asked.doubt, changed=changed)
        return Done(f"Not done, I ask again: {row.title}", raised.value, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> AskAgain:
        from jess.commands.effects.examples import example_yes  # noqa: PLC0415 - examples use the commands

        return cls(effect_id=await example_yes(session))


_WHY = "It changed since you said yes, or your yes got too old"


def _as_now(asked: ApproveEffect, target: TargetState | None) -> Wanted:
    return Wanted.by(asked.wanted().asker, asked.effect.build().for_target(target), target)


def _changed(asked: ApproveEffect, target: TargetState | None) -> tuple[Fact, ...]:
    """What isn't as the card you approved said, one line each."""
    if _version(asked.target) == _version(target):
        if asked.to_usual:
            return ()  # its own lines say whom it goes to now
        return (Fact(label="Asked again", value="Your yes came more than an hour before I could do it"),)
    was, now = (each.facts if each else {} for each in (asked.target, target))
    lines = [
        Fact(
            label=f"Changed: {label}"[:_VALUE],
            value=f"{was.get(label, 'nothing')} → {now.get(label, 'nothing')}"[:_VALUE],
        )
        for label in dict.fromkeys([*was, *now])
        if was.get(label) != now.get(label)
    ]
    return tuple(lines) or (Fact(label="Changed", value="It was edited since you said yes"),)


def _version(target: TargetState | None) -> str | None:
    return target.version if target else None


def _as_grant(row: ApprovalGrant, claim: Claim) -> Grant:
    return Grant(
        id=row.id,
        user=row.user_id,
        connection=row.connection,
        action=row.action,
        digest=row.digest,
        target=row.target,
        version=row.target_version,
        event=claim.event,
        mail=claim.mail,
        send=claim.send,
        file=claim.file,
        tool=claim.tool,
        expires_at=row.expires_at,
    )


def _user(work: Work) -> UUID:
    if work.user_id is None:
        msg = "An effect is someone's"
        raise RuntimeError(msg)
    return work.user_id
