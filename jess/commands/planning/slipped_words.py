"""The words of what slipped (features §12, D153; voice: Questions): the line of the new times, and the cards that ask."""

from collections.abc import Sequence
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from jess.commands.decisions.templates import ChoosePayload, Option
from jess.commands.planning.offers import Offer, OfferedMove, WhyOffered
from jess.commands.planning.result import WayOutKind
from jess.commands.planning.saying import MOVE, day_words, markdown, moment_words, moves_line, named


def slipped_line(moves: Sequence[OfferedMove], zone: ZoneInfo, now: datetime) -> str:
    """The one line of a day's new times. One in several parts is said by the first."""
    firsts = list({each.item_id: each for each in reversed(moves)}.values())[::-1]
    what = moves_line(firsts, zone, now)
    if len(firsts) == 1:
        return f"Moved {what}: its time passed and it wasn't done"
    return f"Moved {len(firsts)} things that weren't done in their time: {what}"


def slipped_card(about: Offer, zone: ZoneInfo, now: datetime) -> ChoosePayload:
    """With the ways out there are: what it takes to fit, next week, or drop it."""
    new = next((each for each in about.moves if each.was is None and each.now is not None), None)
    others = {each.item_id: each.title for each in about.moves if each.was is not None}
    due = _due(about.due, zone, now)
    title = named((new or (*about.moves, *about.stuck)[0]).title)
    if new is None or new.now is None:
        line = f"It slipped{due}, and there is no time left for it before next week."
        return ChoosePayload(title=f"{title} has no time left this week", line=line, options=_ways(about, zone, now))
    at = moment_words(new.now.starts_at, zone, now)
    yes = Option(key=MOVE, label=f"Plan it {at}")
    question = f"Plan {title} {at}?"
    if about.why is WhyOffered.ROOM:
        it = len(others) == 1
        what = named(next(iter(others.values()))) if it else f"{len(others)} others"
        line = f"It slipped{due}, and it fits {at} only if {what} {'moves' if it else 'move'}."
        yes, question = Option(key=MOVE, label=f"Move {'it' if it else 'them'}"), f"Make room for {title}?"
    elif about.why is WhyOffered.LATE:
        line = f"It slipped{due}. This is the first free time after that."
    elif about.within_rules:
        line = f"It slipped{due}, and this time is free now."
    else:
        line = f"It slipped{due}, and the only time left goes against a limit or a time you prefer."
    return ChoosePayload(title=question, line=markdown(line), options=[yes, *_ways(about, zone, now)])


def _ways(about: Offer, zone: ZoneInfo, now: datetime) -> list[Option]:
    late = about.due is not None and about.due >= now.astimezone(zone).date() and about.why is not WhyOffered.FULL
    label = "Do it late, next week" if late else "Do it next week"
    return [Option(key=WayOutKind.NEXT_WEEK, label=label), Option(key=WayOutKind.DROP, label="Drop it")]


def _due(due: date | None, zone: ZoneInfo, now: datetime) -> str:
    if due is None:
        return ""
    if due < now.astimezone(zone).date():
        return f" and was due {due:%d/%m}"
    return f" and is due {day_words(datetime.combine(due, time(12), zone), zone, now)}"
