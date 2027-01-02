"""
The automatic reply when the time off it is for changes (features §7b, D207): a card asks to move it, or to turn it off.

Nothing changes in Gmail before your yes, so no answer leaves the reply as it is. Each new time is asked about once. A
card whose times are no longer those of the time off closes by itself. What can't be looked at now is looked at again
in an hour, while the reply still answers. Either may come first: a reply without a time off is tied to the one that
comes.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Self
from uuid import UUID, uuid7

from sqlalchemy import Select, exists, or_, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.auto_reply.away import Away, away_during, time_off_of
from jess.commands.auto_reply.effects import REPLY_MAX, TurnOffReply, TurnOnReply
from jess.commands.auto_reply.opening import open_auto_reply
from jess.commands.auto_reply.saying import Audience, answers_at, days, words_of
from jess.commands.auto_reply.writing import Wish, write_reply
from jess.commands.calendars.days import times_of
from jess.commands.connections.views import vault_name
from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState, database_now
from jess.commands.effects.approving import asked_of
from jess.commands.effects.cards import KIND, matter_named
from jess.commands.effects.doing import act
from jess.commands.effects.requesting import DeclinedError, RequestEffect
from jess.commands.followers import follow_tables
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.zones import zone_or_utc
from jess.db.auto_reply_models import AutoReplyRow, AutoReplyTie
from jess.db.connection_models import Connection
from jess.db.effect_models import Decline
from jess.db.models import Decision
from jess.db.time_off_models import TimeOff
from jess.db.user import require_user
from jess.jobs import defer_at, job
from jess.providers.problems import PermissionMissingError, ProviderError
from shared.core.logging import get_logger
from shared.reply_contract import AutoReply

_AGAIN = timedelta(hours=1)
_ACTIONS = frozenset({TurnOnReply.action, TurnOffReply.action})
_NOTHING = Outcome(result=RunResult.SILENT, output="The automatic reply fits your time off")


@dataclass(frozen=True)
class _Moved:
    """A reply that no longer fits its time off. `now`: the time off as it is, None once there is none."""

    row: AutoReplyRow
    account: Connection
    now: TimeOff | None


def _answering(at: datetime) -> Select[AutoReplyRow, AutoReplyTie]:
    """Of each account, the last thing Jess did to its reply, when that still answers, with its tie or None."""
    row, tie = AutoReplyRow, AutoReplyTie
    last = select(row.id).ext(distinct_on(row.connection_id)).order_by(row.connection_id, row.id.desc()).subquery()
    query = select(row, tie).join(last, last.c.id == row.id).outerjoin(tie, tie.reply_id == row.id)
    return query.where(row.answers_until > at).execution_options(populate_existing=True)


async def _tie(session: AsyncSession, at: datetime) -> None:
    """Each reply without a time off, to the one that now shares its days."""
    zone = await zone_or_utc(session)
    for each, tie in (await session.execute(_answering(at))).all():
        account = await session.get(Connection, each.connection_id)
        after = AutoReply.model_validate(each.after)
        if tie is not None or account is None or after.starts_at is None or after.ends_at is None:
            continue
        away = await away_during(session, account.space_id, after.starts_at, after.ends_at, zone)
        if away is not None:
            ids = {"reply_id": each.id, "user_id": await require_user(session)}
            await session.execute(insert(AutoReplyTie).values(**ids, **away.model_dump()).on_conflict_do_nothing())


async def _moved(session: AsyncSession, at: datetime) -> list[_Moved]:
    """The replies that answer for a time off that changed."""
    found, zone = list[_Moved](), await zone_or_utc(session)
    for each, tie in (await session.execute(_answering(at))).all():
        account = await session.get(Connection, each.connection_id)
        if account is None or tie is None:
            continue
        was = Away.of(tie)
        now = await time_off_of(session, account.space_id, was, zone)
        if now is None or Away.of(now) != was:
            found.append(_Moved(each, account, now))
    return found


async def queue_following(session: AsyncSession) -> None:
    """After your time off or a reply changed, in the same transaction."""
    at = await database_now(session)
    await _tie(session, at)
    if await _moved(session, at) or await _open_cards(session):
        await queue_run(session, follow, NewRun(RunKind.MODEL, "background"))


follow_tables(("time_off", "auto_replies"), queue_following)


@job(name="auto_reply.look_again")
async def look_again(session: AsyncSession) -> None:
    await queue_following(session)


async def _open_cards(session: AsyncSession) -> dict[UUID, str]:
    """The cards of this module that wait for you, with what each is about."""
    query = select(Decision).where(Decision.kind == KIND.name, Decision.state == DecisionState.OPEN)
    found = {}
    for card in (await session.execute(query.execution_options(populate_existing=True))).scalars().all():
        effect = (await asked_of(session, card.id)).effect
        if effect.action in _ACTIONS and effect.arguments.get("follows") is not None:
            found[card.id] = card.matter_key
    return found


class CloseReplyCards(Command[None]):
    """What they ask is no longer so: your time off changed again. It is no answer of yours."""

    command = "auto_reply.close_cards"
    decision_ids: tuple[UUID, ...]

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(Decision).where(
            Decision.id.in_(self.decision_ids), Decision.kind == KIND.name, Decision.state == DecisionState.OPEN
        )
        for card in (await session.execute(query.order_by(Decision.id).with_for_update())).scalars().all():
            await close(session, card, DecisionState.DISMISSED, None)
        return Done("Your time off changed again, so I no longer ask about the automatic reply", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.effects.examples import example_card  # noqa: PLC0415 - examples use the commands

        return cls(decision_ids=((await example_card(session)).id, uuid7()))


@agent_job(name="auto_reply.follow_run")
async def follow(held: HeldRun) -> Outcome:
    async with held.record.transaction() as session:
        moved = await _moved(session, await database_now(session))
        cards = await _open_cards(session)
    asked, left, refused, fits = 0, False, False, set[str]()
    for each in moved:
        try:
            effect = await _wanted(held, each)
            if effect is None:
                continue
            fits.add(_matter_key(effect))
            if await _was_asked(held, effect):
                continue
            effect = await _written(held, each, effect) if isinstance(effect, TurnOnReply) else effect
            await act(held.work(frozenset({RequestEffect.command})), held.client, effect)
            asked += 1
        except DeclinedError:
            continue
        except PermissionMissingError:
            # You turned it off: nothing can be asked, and looking again changes nothing
            refused = True
        except (ProviderError, CommandError) as error:
            get_logger().info(
                "An automatic reply couldn't be looked at", reply=str(each.row.id), error=type(error).__name__
            )
            left = True
    stale = tuple(card for card, matter in cards.items() if matter not in fits)
    if stale and not left:
        async with held.work(frozenset({CloseReplyCards.command})).transaction() as session:
            await execute(session, CloseReplyCards(decision_ids=stale), actor=Actor.JESS)
    if left:
        async with held.record.transaction() as session:
            await defer_at(session, await database_now(session) + _AGAIN, look_again)
        return Outcome(result=RunResult.FAILED, output="I couldn't look at an automatic reply. I try again in an hour")
    if refused and not asked:
        words = "Your time off changed, and I may no longer change the automatic reply: look at it in Gmail"
        return Outcome(result=RunResult.FAILED, output=words)
    return Outcome(result=RunResult.NEEDS_YOU, output="Asked about the automatic reply") if asked else _NOTHING


async def _wanted(held: HeldRun, moved: _Moved) -> TurnOnReply | TurnOffReply | None:
    """What to ask, with the text that is there. None: the reply answers no more, as you turned it off in Gmail."""
    row, account = moved.row, moved.account
    async with held.record.transaction() as session:
        provider = await open_auto_reply(session, held.client, account.id)
        zone, at = await zone_or_utc(session), await database_now(session)
    there = await provider.read()
    if not answers_at(there, at):
        return None
    shared = {
        "connection": vault_name(account),
        "connection_id": account.id,
        "space_id": account.space_id,
        "account": account.name[:200],
        "zone": zone.key,
        "follows": row.id,
    }
    if moved.now is None:
        return TurnOffReply.model_validate(shared | {"why": "This time off is no longer in your calendar"})
    starts_at, ends_at = times_of(moved.now, zone)
    if ends_at <= at:
        return TurnOffReply.model_validate(shared | {"why": f"Your time off is now {days(starts_at, ends_at, zone)}"})
    only = Audience.ORGANIZATION if there.organization_only else Audience.EVERYONE
    return TurnOnReply.model_validate(
        shared
        | {
            "why": f"Your time off is now {days(starts_at, ends_at, zone)}",
            "starts_at": starts_at,
            "ends_at": ends_at,
            "audience": Audience.CONTACTS if there.contacts_only else only,
            # Written in Gmail since, it may have no words, or more than Jess writes
            "text": words_of(there)[:REPLY_MAX] or AutoReply.model_validate(row.after).text,
            "away": Away.of(moved.now),
        }
    )


def _matter_key(effect: TurnOnReply | TurnOffReply) -> str:
    return matter_named(effect.connection, effect.action, effect.matter)


async def _was_asked(held: HeldRun, effect: TurnOnReply | TurnOffReply) -> bool:
    """Its card waits, or you answered it. One closed by code asks again when the times come back."""
    answered = DecisionState.OPEN, DecisionState.ANSWERED, DecisionState.EXPIRED
    card = exists().where(Decision.matter_key == _matter_key(effect), Decision.state.in_(answered))
    declined = exists().where(
        Decline.connection == effect.connection, Decline.action == effect.action, Decline.target == effect.matter
    )
    async with held.record.transaction() as session:
        return bool((await session.execute(select(or_(card, declined)))).scalar_one())


async def _written(held: HeldRun, moved: _Moved, effect: TurnOnReply) -> TurnOnReply:
    """With its dates written again. Without a model's answer, the card says to look at them."""
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands

    async with held.record.transaction() as session:
        zone = await zone_or_utc(session)
    wish = Wish(
        connection_id=moved.account.id,
        space_id=effect.space_id,
        starts_at=effect.starts_at,
        ends_at=effect.ends_at,
        zone=zone,
        now_says=effect.text,
    )
    try:
        return effect.model_copy(update={"text": await write_reply(held, wish)})
    except ModelCallError:
        why = f"{effect.why}. I couldn't write the text again: look at its dates"
        return effect.model_copy(update={"why": why})
