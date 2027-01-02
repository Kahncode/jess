"""
Answering a card about the plan (features §7, §9b): one tap, one change set, one undo, with its events.

A yes to other times is checked against your calendars as they are at that moment, and writes the events with the
answer. One that came too late, as a time it offered was taken, does nothing: it says so, and the card offers what is
free now. While a calendar can't be read, nothing is moved and the card stays.
"""

import asyncio
import uuid
from datetime import datetime
from typing import Any, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.answering import open_card
from jess.commands.decisions.beside import Beside
from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.templates import ChooseAnswer, Template
from jess.commands.decisions.views import Answered, DecisionState, DecisionView, card_view, database_now, item_space
from jess.commands.items.common import quoted
from jess.commands.items.lifecycle import Drop
from jess.commands.layer import Actor, Command, CommandError, Done, Executed
from jess.commands.planning.beside import conflicts_of
from jess.commands.planning.beside_card import beside_card
from jess.commands.planning.cards import (
    MOVES,
    NO_FIT,
    about_of,
    close_matters,
    example_card,
    matter_of,
    open_matters,
    raise_about,
)
from jess.commands.planning.freeing import free_blocks
from jess.commands.planning.fresh import get_around, refresh
from jess.commands.planning.gathering import Focus, Gathered, gather
from jess.commands.planning.in_time_off import or_in_time_off
from jess.commands.planning.late import for_late
from jess.commands.planning.offer_words import MOVE, moment_words, moved_words, planned_words
from jess.commands.planning.offers import NoPlace, Offer, WhyOffered, for_conflicts, for_task, still_good
from jess.commands.planning.own_answers import answered
from jess.commands.planning.placing import place_there
from jess.commands.planning.refusing import why_words
from jess.commands.planning.result import Refusal, RefusedError, WayOutKind, WhyRefused
from jess.commands.planning.settled import close_open
from jess.commands.planning.slipping import for_slipped
from jess.commands.planning.taking import changes_from, write_changes
from jess.commands.planning.ways_out import MoveToNextWeek, next_week
from jess.commands.planning.writing import AllowedException, WritePlan, changes_of
from jess.commands.secrets.client import SecretsClient
from jess.commands.series import clock
from jess.db.time_off_models import TimeOffYes
from jess.db.user import require_user

_TAKEN = "That time was taken meanwhile."


class CalendarUnreadError(CommandError):
    code = "calendar_unread"

    def __init__(self) -> None:
        super().__init__("I can't read your calendars right now, so nothing moved")


class RuleUnansweredError(CommandError):
    code = "rule_unanswered"

    def __init__(self, refusal: Refusal) -> None:
        super().__init__(why_words(refusal))


class AllowedTime(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    item_id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime


class AnswerPlanCard(Command[Answered]):
    """A yes to the times a card offered, with the plan's write. It goes with the write of their events."""

    command = "plan.answer"
    decision_id: UUID
    version: int
    option: str
    write: WritePlan
    # Your yes to this very thing at this very time, while its space is off: a later plan leaves it there
    in_time_off: AllowedTime | None = None

    async def apply(self, session: AsyncSession) -> Done[Answered]:
        row, _ = await open_card(session, self.decision_id, self.version)
        # First, so that it stays as you answered it: the write closes the open cards about what it moves
        await close(session, row, DecisionState.ANSWERED, ChooseAnswer(option=self.option))
        done = await self.write.apply(session)
        if self.in_time_off is not None:
            ids = {"id": uuid.uuid7(), "user_id": await require_user(session)}
            await session.execute(insert(TimeOffYes).values(**ids, **self.in_time_off.model_dump()))
        answered = Answered(card=card_view(row, await database_now(session)), summary=done.summary)
        return Done(done.summary, answered, space_id=await item_space(session, row.item_id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        write = await WritePlan.example(session)
        card = await example_card(session)
        [new] = write.added
        allowed = AllowedTime(item_id=new.item_id, starts_at=new.starts_at, ends_at=new.ends_at)
        return cls(decision_id=card.id, version=card.version, option=MOVE, write=write, in_time_off=allowed)


class TakeWayOut(Command[None]):
    """Next week, or drop, for what a card is about. What is on top of something else gives up its time."""

    command = "plan.way_out"
    decision_id: UUID
    way: WayOutKind

    async def apply(self, session: AsyncSession) -> Done[None]:
        about = await about_of(session, self.decision_id)
        items = {} if about is None else _items_of(about)
        if about is not None:
            # First, so that it stays as you answered it: each task settled would take its part out of it
            await close_open(session, [matter_of(about)])
        for item_id in items:
            if self.way is WayOutKind.DROP:
                await Drop(item_id=item_id).apply(session)
                continue
            await MoveToNextWeek(item_id=item_id, week=await next_week(session, clock.now())).apply(session)
            if isinstance(about, Offer):
                await free_blocks(session, [item_id])
        what = quoted(next(iter(items.values()))) if len(items) == 1 else f"{len(items)} tasks"
        dropped = self.way is WayOutKind.DROP
        return Done(f"Dropped {what}" if dropped else f"Moved {what} to next week", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(decision_id=(await example_card(session)).id, way=WayOutKind.NEXT_WEEK)


def _items_of(about: Offer | NoPlace) -> dict[UUID, str]:
    if isinstance(about, NoPlace):
        return {about.item_id: about.title}
    # What would make room for one that slipped isn't asked about
    every = [each for each in (*about.moves, *about.stuck) if not about.slipped or each.item_id == about.item_id]
    return {each.item_id: each.title for each in every}


class _PlanCard(DecisionKind):
    template = Template.CHOOSE
    words = CardWords.ITEMS

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if isinstance(answer, ChooseAnswer) and answer.option in (WayOutKind.NEXT_WEEK, WayOutKind.DROP):
            return TakeWayOut(decision_id=card.id, way=WayOutKind(answer.option))
        return None  # leave it: closing the card is all

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:
        about = await about_of(session, card.id)
        return None if about is None else await beside_card(session, about)

    async def carry_out(
        self, session: AsyncSession, client: SecretsClient, card: DecisionView, answer: AnyAnswer
    ) -> Executed[Answered] | None:
        if not isinstance(answer, ChooseAnswer) or answer.option not in (MOVE, WayOutKind.ALLOW_EXCEPTION):
            return None
        about = await about_of(session, card.id)
        assert about is not None  # noqa: S101 - every card of these kinds has it
        return await _take(session, client, card, about, answer.option)


class NoFitCard(_PlanCard):
    name = NO_FIT


class MovesCard(_PlanCard):
    name = MOVES


for _kind in (NoFitCard(), MovesCard()):
    register_kind(_kind)


async def _gathered(session: AsyncSession, client: SecretsClient, now: datetime) -> Gathered:
    try:
        await refresh(session, client, now)
        return await get_around(session, client, await answered(session, lambda: gather(session, now)))
    except RefusedError as error:
        if error.refusal.why is WhyRefused.RULE_UNANSWERED:
            raise RuleUnansweredError(error.refusal) from error
        raise CalendarUnreadError from error


async def _take(
    session: AsyncSession, client: SecretsClient, card: DecisionView, about: Offer | NoPlace, option: str
) -> Executed[Answered]:
    """The syncs of your calendars are held from the first read until the end, so what is free stays so."""
    now = clock.now()
    gathered = await _gathered(session, client, now)

    def within(write: WritePlan) -> AnswerPlanCard:
        ids = {"decision_id": card.id, "version": card.version}
        return AnswerPlanCard(**ids, option=option, write=write, in_time_off=_in_time_off(about))

    changes, exception, zone = None, None, gathered.horizon.zone
    if isinstance(about, Offer):
        new = any(each.was is None for each in about.moves)
        said = (planned_words if new else moved_words)(about.moves, zone, now)
        if not new:
            said = said.split(": something in your calendar")[0]
        if still_good(gathered, about):
            changes = changes_from(gathered, about.moves)
            if about.rule_id is not None and about.item_id is not None:
                exception = _allowed(gathered, about.item_id, about.rule_id)
    else:
        assert about.rule_id is not None  # noqa: S101 - its options have an exception only with a rule
        assert about.at is not None  # noqa: S101
        said = f"Planned {moment_words(about.at.starts_at, zone, now)}"
        focus = Focus(about.item_id, about.rule_id)
        beside = await answered(session, lambda: gather(session, now, focus=focus))
        alone = await get_around(session, client, beside)
        try:
            plan = await asyncio.to_thread(place_there, alone.week, about.item_id, about.at.starts_at)
            changes = changes_of(alone, plan)
            exception = _allowed(alone, about.item_id, about.rule_id)
        except RefusedError as error:
            if error.refusal.why is not WhyRefused.NO_LONGER_FREE:
                raise
    if changes is None:
        return await _offer_again(session, gathered, card, about)
    return await write_changes(
        session, client, changes, said=said, actor=Actor.YOU, now=now, exception=exception, within=within
    )


def _in_time_off(about: Offer | NoPlace) -> AllowedTime | None:
    if isinstance(about, NoPlace) or about.why is not WhyOffered.TIME_OFF:
        return None
    [one] = about.moves
    assert one.now is not None  # noqa: S101 - the time it asks for
    return AllowedTime(item_id=one.item_id, starts_at=one.now.starts_at, ends_at=one.now.ends_at)


def _allowed(gathered: Gathered, item_id: UUID, rule_id: UUID) -> AllowedException:
    return AllowedException(item_id=item_id, rule_id=rule_id, until=gathered.week.period.ends_at)


def _now_free(gathered: Gathered, about: Offer | NoPlace) -> Offer | NoPlace | None:
    if isinstance(about, Offer) and about.why is WhyOffered.CONFLICT:
        blocks = {each.block_id for each in (*about.moves, *about.stuck)}
        return for_conflicts(gathered, [each for each in conflicts_of(gathered) if each.block.id in blocks])
    if about.item_id is None or about.item_id not in gathered.wanted:
        return None
    if isinstance(about, Offer) and about.slipped:
        return or_in_time_off(gathered, about.item_id, for_slipped(gathered, about.item_id))
    found = for_late(gathered, about.item_id) or for_task(gathered, about.item_id)
    return or_in_time_off(gathered, about.item_id, found)


async def _offer_again(
    session: AsyncSession, gathered: Gathered, card: DecisionView, about: Offer | NoPlace
) -> Executed[Answered]:
    """Not an answer: the card stays open with what is free now, or closes when there is nothing left to ask."""
    now = gathered.week.now
    found = await asyncio.to_thread(_now_free, gathered, about)
    if found is None:
        await close_matters(session, [matter_of(about)])
        said = f"{_TAKEN} Nothing else is free now, so I changed nothing."
        shown = card.model_copy(update={"state": DecisionState.DISMISSED})
        return Executed(change_set_id=None, value=Answered(card=shown, summary=said))
    shown = await raise_about(session, found, now, again=True, note=_TAKEN)
    said = f"{_TAKEN} The card shows what is free now."
    return Executed(change_set_id=None, value=Answered(card=shown or card, summary=said))


async def offer_again(session: AsyncSession, item_id: UUID, gathered: Gathered) -> None:
    """After an exception you allowed in the Week came too late: its open card shows what is free now."""
    about = next((each for each in (await open_matters(session)).values() if each.item_id == item_id), None)
    if about is not None and (found := await asyncio.to_thread(_now_free, gathered, about)) is not None:
        await raise_about(session, found, gathered.week.now, again=True, note=_TAKEN)
