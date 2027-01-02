"""An event on a card: its title in quotes, its times where you are, and all the words a run wrote. Always plain text."""

from collections.abc import Sequence
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from jess.commands.decisions.templates import Fact
from jess.commands.effects.actions import Recipient, TargetState
from jess.providers.writing import EventContent, KeptEvent
from shared.calendar_contract import EventTime

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_TITLE, _VALUE = 60, 200
# Of a name in a title that has two
BRIEF = 45
# Of an action, on its card
MOST_FACTS = 12


def plain(text: str) -> str:
    """On one line, without what doesn't show, such as a mark that turns the text around."""
    return " ".join("".join(each if each.isprintable() else " " for each in text).split())


def named(title: str) -> str:
    title = plain(title) or "No title"
    return f'"{title if len(title) <= _TITLE else title[: _TITLE - 1].rstrip() + "…"}"'


def named_briefly(name: str) -> str:
    """For a title with two names."""
    name = plain(name) or "Untitled"
    return f'"{name if len(name) <= BRIEF else name[: BRIEF - 1].rstrip() + "…"}"'


def day_name(day: date) -> str:
    """As "Thu 24/12"."""
    return f"{_DAYS[day.weekday()]} {day:%d/%m}"


def moment(time: EventTime, zone: ZoneInfo) -> str:
    """As "Thu 24/12, 16:00", or "Thu 24/12" for a whole day."""
    if time.at is not None:
        local = time.at.astimezone(zone)
        return f"{_DAYS[local.weekday()]} {local:%d/%m, %H:%M}"
    return "" if time.on is None else day_name(time.on)


def span(starts: EventTime, ends: EventTime, zone: ZoneInfo) -> str:
    """As "Thu 24/12, 16:00 to 16:30", or "Thu 24/12 to Fri 25/12, all day"."""
    if starts.at is not None and ends.at is not None:
        same_day = starts.at.astimezone(zone).date() == ends.at.astimezone(zone).date()
        until = f"{ends.at.astimezone(zone):%H:%M}" if same_day else moment(ends, zone)
        return f"{moment(starts, zone)} to {until}"
    last = None if ends.on is None else EventTime(on=ends.on - timedelta(days=1))
    if last is None or last == starts:
        return f"{moment(starts, zone)}, all day"
    return f"{moment(starts, zone)} to {moment(last, zone)}, all day"


def when(content: EventContent, zone: ZoneInfo) -> str:
    starts = EventTime(at=content.starts_at, on=content.starts_on)
    return span(starts, EventTime(at=content.ends_at, on=content.ends_on), zone)


def lines(label: str, text: str) -> list[Fact]:
    """The whole text, on as many lines as it takes: what you approve is never cut."""
    text = plain(text)
    parts = [text[start : start + _VALUE].strip() for start in range(0, len(text), _VALUE)]
    return [Fact(label=label, value=part) for part in parts if part]


def state_of(kept: KeptEvent, content: EventContent, zone: ZoneInfo) -> TargetState:
    """The event as a card says it now. What differs later is told by these same labels."""
    guests = kept.guests or ()
    said = {
        "Event": named(content.title),
        "When": when(content, zone),
        "Place": plain(content.place),
        "Description": plain(content.description),
        "Guests": ", ".join(sorted(guests)),
    }
    facts = {label: value[:_VALUE].strip() for label, value in said.items() if value}
    return TargetState(
        version=kept.etag,
        facts=facts,
        recipients=tuple(
            Recipient(address=each, name=plain(kept.guest_names.get(each, "")) or None) for each in guests
        ),
    )


def guest_facts(guests: Sequence[Recipient], most: int) -> list[Fact]:
    """How many people Google emails, then who, on at most this many lines."""
    if not guests:
        return []
    count = f"{len(guests)} {'guest' if len(guests) == 1 else 'guests'}"
    # By address: a name may be anyone's
    return [Fact(label="Google emails", value=count), *_who([each.address for each in guests], most)]


def people(label: str, addresses: Sequence[str]) -> list[Fact]:
    """All of them: whom you invite is never cut."""
    return [Fact(label=label, value=each.value) for each in _who(addresses, len(addresses))]


def _who(addresses: Sequence[str], most: int) -> list[Fact]:
    rows: list[list[str]] = [[]]
    for each in addresses:
        if len(", ".join([*rows[-1], each])) > _VALUE:
            rows.append([])
        rows[-1].append(each[:_VALUE])
    if len(rows) > most:
        left = len(addresses) - sum(len(row) for row in rows[: most - 1])
        rows = [*rows[: most - 1], [f"and {left} more"]]
    return [Fact(label="Guests", value=", ".join(row)) for row in rows if row]
