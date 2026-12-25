"""The words of the cards about the plan (daily-1-planning.js; voice: Questions), written by code from what they offer."""

from collections.abc import Sequence
from datetime import datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.templates import ChoosePayload, Option
from jess.commands.planning.offers import NoPlace, Offer, OfferedMove, WhyOffered
from jess.commands.planning.result import WayOutKind
from jess.commands.scheduling.kinds import (
    BreakPerHourRule,
    GapRule,
    HoursRule,
    LimitDayRule,
    LimitWeekRule,
    LongestTaskRule,
    LongestWithoutBreakRule,
    NoGoRule,
    PreferredRule,
)
from jess.commands.scheduling.rules import RuleView, list_rules
from jess.commands.scheduling.windows import list_windows

MOVE, LEAVE = "move", "leave"
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_TITLE = 60


def day_words(at: datetime, zone: ZoneInfo, now: datetime) -> str:
    """As "today", "Thursday", or "Thu 31/12" once that isn't in the next six days."""
    day, today = at.astimezone(zone).date(), now.astimezone(zone).date()
    if day == today:
        return "today"
    name = _DAYS[day.weekday()]
    return name if today < day < today + timedelta(days=7) else f"{name[:3]} {day:%d/%m}"


def moment_words(at: datetime, zone: ZoneInfo, now: datetime) -> str:
    return f"{day_words(at, zone, now)} {at.astimezone(zone):%H:%M}"


def named(title: str) -> str:
    """An item's title in quotes, cut to what a card's question holds."""
    title = " ".join(title.split())
    return f'"{title if len(title) <= _TITLE else title[: _TITLE - 1].rstrip() + "…"}"'


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def length_words(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return f"{rest} min" if not hours else f"{hours} h {rest:02}" if rest else f"{hours} h"


async def rule_words(session: AsyncSession, rule: RuleView) -> str:
    """As the list of your rules says it: "Work, only in Work hours"."""
    said = rule.parameters
    days = "".join(f", {_DAYS[each][:3]}" for each in getattr(said, "days", None) or ())
    match said:
        case HoursRule(windows=windows):
            names = [each.name for each in await list_windows(session) if each.id in windows]
            what = f"only in {', '.join(names)}{days}" if names else f"only on {days[2:]}"
        case NoGoRule(starts=starts, ends=ends):
            what = f"nothing from {starts:%H:%M} to {ends:%H:%M}{days}"
        case PreferredRule(starts=starts, ends=ends):
            what = f"rather from {starts:%H:%M} to {ends:%H:%M}{days}"
        case GapRule(minutes=minutes):
            what = f"a gap of {length_words(minutes)}"
        case LimitDayRule(minutes=minutes, tasks=tasks):
            what = f"at most {length_words(minutes) if minutes else f'{tasks} tasks'} a day"
        case LimitWeekRule(minutes=minutes):
            what = f"at most {length_words(minutes)} a week"
        case LongestTaskRule(minutes=minutes):
            what = f"at most {length_words(minutes)} in one go"
        case LongestWithoutBreakRule(minutes=minutes):
            what = f"at most {length_words(minutes)} without a break"
        case BreakPerHourRule(break_minutes=minutes):
            what = f"a break of {length_words(minutes)} for each hour of work"
    scope = rule.applies_to
    subject = scope.name or (scope.mode.value if scope.mode else None)
    return _capital(f"{subject}, {what}" if subject else what)


async def no_place_words(session: AsyncSession, about: NoPlace, zone: ZoneInfo, now: datetime) -> ChoosePayload:
    due = day_words(datetime.combine(about.due, time(12), zone), zone, now)
    title = f"{named(about.title)} doesn't fit {due if due == 'today' else f'before {due}'}"
    after = f"It comes after {named(about.after[0].title)}" if about.after else ""
    options = []
    if about.at is not None and about.rule_id is not None:
        at = moment_words(about.at.starts_at, zone, now)
        only = f"{after}, and the only time left is {at}." if after else f"The only time left is {at}."
        line = only + await _breaks(session, about.rule_id)
        options.append(Option(key=WayOutKind.ALLOW_EXCEPTION, label=f"Allow {at}, this once"))
    else:
        line = f"{after}, and no time is left before then." if after else "No time is left before then."
    options.append(Option(key=WayOutKind.NEXT_WEEK, label="Do it late, next week"))
    drops = WayOutKind.DROP in about.ways
    options.append(Option(key=WayOutKind.DROP, label="Drop it") if drops else Option(key=LEAVE, label="Leave it"))
    return ChoosePayload(title=title, line=markdown(line), options=options)


async def offer_words(session: AsyncSession, about: Offer, zone: ZoneInfo, now: datetime) -> ChoosePayload:
    if about.why is WhyOffered.CONFLICT:
        return _conflict_words(about, zone, now)
    if about.why is WhyOffered.LATE:
        return await _late_words(session, about, zone, now)
    new = [each for each in about.moves if each.was is None and each.now is not None]
    first = (new or about.moves)[0]
    assert first.now is not None  # noqa: S101 - a new block, or one that moves before its due date
    title, at = named(first.title), moment_words(first.now.starts_at, zone, now)
    due = _due_words(about, zone, now)
    if about.why is WhyOffered.PLACE:
        line = f"{due} and has no time yet." if due else "It is urgent and has no time yet."
        return ChoosePayload(title=f"Plan {title} {at}?", line=line, options=_options(f"Plan it {at}", "Not now"))
    others = {each.item_id: each.title for each in about.moves if each.was is not None}
    what = named(next(iter(others.values()))) if len(others) == 1 else f"{len(others)} others"
    line = f"{due or 'It is urgent'}, and it fits {at} only if {what} {'moves' if len(others) == 1 else 'move'}."
    options = _options(f"Move {'it' if len(others) == 1 else 'them'}", "Wait for the next replan")
    return ChoosePayload(title=f"Make room for {title}?", line=markdown(line), options=options)


def _due_words(about: Offer, zone: ZoneInfo, now: datetime) -> str:
    return f"It is due {day_words(datetime.combine(about.due, time(12), zone), zone, now)}" if about.due else ""


async def _late_words(session: AsyncSession, about: Offer, zone: ZoneInfo, now: datetime) -> ChoosePayload:
    title = f"{named((about.moves or about.stuck)[0].title)} is planned after its due date"
    due = _due_words(about, zone, now)
    first = about.moves[0].now if about.moves else None
    if first is None:
        options = [Option(key=LEAVE, label="Leave it there"), Option(key=WayOutKind.DROP, label="Drop it")]
        return ChoosePayload(title=title, line=f"{due}, and no time is left before then.", options=options)
    at = moment_words(first.starts_at, zone, now)
    if about.rule_id is None:
        return ChoosePayload(title=title, line=f"{due}.", options=_options(f"Move it to {at}", "Leave it there"))
    line = f"{due}, and the only time left before then is {at}.{await _breaks(session, about.rule_id)}"
    options = _options(f"Allow {at}, this once", "Leave it there")
    return ChoosePayload(title=title, line=markdown(line), options=options)


async def _breaks(session: AsyncSession, rule_id: UUID) -> str:
    rules = await list_rules(session, rule_id)
    return f' That breaks your rule "{await rule_words(session, rules[0])}".' if rules else ""


def _conflict_words(about: Offer, zone: ZoneInfo, now: datetime) -> ChoosePayload:
    every = (*about.moves, *about.stuck)
    if len(every) == 1:
        title = f"{named(every[0].title)} is on top of something else"
    else:
        title = f"{len(every)} planned times are on top of something else"
    if not about.moves:
        it, is_ = ("it", "it is") if len(every) == 1 else ("them", "they are")
        options = [
            Option(key=WayOutKind.NEXT_WEEK, label=f"Move {it} to next week"),
            Option(key=LEAVE, label=f"Leave {it} there"),
        ]
        line = f"Your calendar has something else where {is_}, and no other time is free this week."
        return ChoosePayload(title=title, line=line, options=options)
    if len(about.moves) == 1:
        [one] = about.moves
        assert one.now is not None  # noqa: S101 - what doesn't fit elsewhere is in `stuck`
        at = moment_words(one.now.starts_at, zone, now)
        line = f"The next free time{'' if len(every) == 1 else f' for {named(one.title)}'} is {at}."
        return ChoosePayload(title=title, line=markdown(line), options=_options(f"Move it to {at}", "Leave it there"))
    line = "Your calendar has something else there. I found another time for "
    line += "each." if not about.stuck else f"{len(about.moves)} of them."
    return ChoosePayload(title=title, line=line, options=_options(f"Move {len(about.moves)}", "Leave them there"))


def _options(yes: str, no: str) -> list[Option]:
    return [Option(key=MOVE, label=yes), Option(key=LEAVE, label=no)]


def markdown(text: str) -> str:
    """A title of yours in a card's line is text: nothing in it is a tag."""
    return text.replace("<", "&lt;")


def moves_line(moves: Sequence[OfferedMove], zone: ZoneInfo, now: datetime) -> str:
    """As "Quote" to Friday 10:00, "Outline" to Friday 11:00."""
    said = [f"{named(each.title)} to {moment_words(each.now.starts_at, zone, now)}" for each in moves if each.now]
    return ", ".join(said)


def moved_words(moves: Sequence[OfferedMove], zone: ZoneInfo, now: datetime) -> str:
    """The one line of the blocks that appointments moved."""
    what = moves_line(moves, zone, now)
    if len(moves) == 1:
        return f"Moved {what}: something in your calendar took its time"
    return f"Moved {len(moves)} things that your calendar took the time of: {what}"


def planned_words(moves: Sequence[OfferedMove], zone: ZoneInfo, now: datetime) -> str:
    """The line of a new task that found free time."""
    new = [each for each in moves if each.now is not None and each.was is None]
    if not new or new[0].now is None:
        return "Planned"
    at = moment_words(new[0].now.starts_at, zone, now)
    parts = f" in {len(new)} parts, from" if len(new) > 1 else ""
    return f"Planned {named(new[0].title)}{parts} {at}"
