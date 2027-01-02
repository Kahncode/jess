"""
"Coach me", in a chat (features §10): the same as the part of the weekly review, from a run of its own.

What to try is asked there in words. A yes to a limit for a week is a card, since a rule changes only on a tap (D93).
"""

from datetime import date

from pydantic import BaseModel, ConfigDict

from jess.commands.calendars.days import zone_or_utc
from jess.commands.coaching.rows import read_facts
from jess.commands.coaching.wording import coach
from jess.commands.items.common import ItemRef
from jess.commands.layer import CommandError
from jess.commands.objectives.commands import ChooseForWeek, ItemIds
from jess.commands.reviews.weeks import nearest_week
from jess.commands.routines.kinds import PartRow
from jess.commands.runs.apart import run_apart
from jess.commands.runs.leases import finish
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.scheduling.rules import NewRule
from jess.outside.sources import Whose, declare
from jess.tools.registry import CHAT_ONLY, Call, Nothing, Result, tool


class _Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArguments(_Arguments):
    pass


class ToTry(BaseModel):
    # The one week it is for, by its first day
    week: date
    # One of the two: the rule, as `rules_propose_add` takes it, or the item, for `objectives_choose`
    rule: NewRule | None
    item: ItemRef | None


class WeekShown(BaseModel):
    """`rows`: what code counted. `said`: what to tell the user of it."""

    said: str | None
    rows: list[PartRow]
    to_try: ToTry | None
    untrusted: bool


class ChosenForWeek(_Arguments):
    item_ids: ItemIds
    # Any day of it
    week: date


declare(ToTry, Whose.YOURS)
declare(WeekShown, Whose.ROW)


@tool(
    "coaching_read",
    "What the numbers of the user's last weeks show, and at most one thing to try next week: for when they ask to be"
    " coached, or how their week goes. Give them `said` with its numbers, and ask about `to_try` in one question. Once"
    " they say yes, use `rules_propose_add` with its rule as it is, or `objectives_choose` with its item. No rows:"
    " nothing is worth saying yet, so say that and no more.",
    NoArguments,
    given_to=CHAT_ONLY,
    answers=WeekShown,
)
async def read(call: Call, _: NoArguments) -> Result:
    now = call.clock()
    async with call.transaction() as session:
        zone, week = await zone_or_utc(session), await nearest_week(session, now)
        facts = await read_facts(session, now, week)
    rows, trials = [each.row for each in facts], [each.trial for each in facts if each.trial]
    untrusted = any(each.untrusted for each in [*rows, *trials])
    if not rows:
        return Result("Nothing worth saying yet", WeekShown(said=None, rows=[], to_try=None, untrusted=False))
    here = now.astimezone(zone).replace(tzinfo=None, microsecond=0)
    try:
        async with run_apart(call.held, tainted=untrusted) as held:
            coached = await coach(held, here, rows, trials)
            await finish(held, Outcome(result=RunResult.DELIVER, output=coached.text))
    except CommandError:
        # The rows are true without a word about them
        return Result("Read the numbers", WeekShown(said=None, rows=rows, to_try=None, untrusted=untrusted))
    asked = None if coached.ask is None else trials[coached.ask - 1]
    to_try = None if asked is None else ToTry(week=asked.week, rule=asked.rule, item=asked.item)
    return Result("Read the numbers", WeekShown(said=coached.text, rows=rows, to_try=to_try, untrusted=untrusted))


@tool(
    "objectives_choose",
    "Choose open items as objectives of a week, by any day of it, as the user said. Undone as anything else.",
    ChosenForWeek,
    given_to=CHAT_ONLY,
    answers=Nothing,
    commands=(ChooseForWeek,),
)
async def choose(call: Call, wanted: ChosenForWeek) -> Result:
    done = await call.execute(ChooseForWeek(item_ids=wanted.item_ids, week=wanted.week))
    return Result(done.summary or "It is so already", Nothing())
