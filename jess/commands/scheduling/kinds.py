"""
The kinds of rule Jess knows (tech §3.6), each with its typed parameters, and how strict a rule is.

Bad parameters are refused before any command runs, with their type in the 422 answer. The values themselves are the
user's: the ones a new instance starts from are in `jess.commands.scheduling.starting`, and nowhere else.
"""

from datetime import date, timedelta
from enum import StrEnum
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator

from jess.commands.scheduling.hours import TimeOfDay, Weekday, in_order, refuse


class Strength(StrEnum):
    """How strict a rule is: hard, firm or soft for the solver. Stored: never rename one."""

    ALWAYS = "always"
    # Broken only with your yes
    ASK_FIRST = "ask_first"
    WHEN_POSSIBLE = "when_possible"


class Kind(StrEnum):
    """Stored: never rename one."""

    HOURS = "hours"
    GAP = "gap"
    NO_GO = "no_go"
    LIMIT_DAY = "limit_day"
    LIMIT_WEEK = "limit_week"
    LONGEST_TASK = "longest_task"
    PREFERRED = "preferred"
    LONGEST_WITHOUT_BREAK = "longest_without_break"
    BREAK_PER_HOUR = "break_per_hour"
    # What no other kind says: a script of the library does (`OwnWordsRule`)
    OWN_WORDS = "own_words"


def _once_in_order[T: (int, UUID)](values: tuple[T, ...]) -> tuple[T, ...]:
    return tuple(sorted(set(values)))


Days = Annotated[tuple[Weekday, ...], Field(min_length=1, max_length=7), AfterValidator(_once_in_order)]
WindowIds = Annotated[tuple[UUID, ...], Field(max_length=50), AfterValidator(_once_in_order)]
DayMinutes = Annotated[int, Field(ge=1, le=24 * 60)]
WeekMinutes = Annotated[int, Field(ge=1, le=7 * 24 * 60)]
HourMinutes = Annotated[int, Field(ge=1, le=60)]
_WEEK = timedelta(days=7)


class _Parameters(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class HoursRule(_Parameters):
    """
    The windows it may happen in, the days it may happen on, or both.

    What it doesn't say is inherited (`jess.commands.scheduling.inheritance`).
    """

    kind: Literal[Kind.HOURS] = Kind.HOURS
    windows: WindowIds = ()
    days: Days | None = None

    @model_validator(mode="after")
    def _says_something(self) -> Self:
        if not self.windows and self.days is None:
            refuse("no_hours", "Give windows, days, or both")
        return self


class GapRule(_Parameters):
    """Free time kept after each meeting; on a space, an item or a mode, after each of its tasks."""

    kind: Literal[Kind.GAP] = Kind.GAP
    minutes: DayMinutes


class _BetweenRule(_Parameters):
    # Every day when not given. The times follow you (tech §3.10)
    days: Days | None = None
    starts: TimeOfDay
    # 00:00: the day's end
    ends: TimeOfDay

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        in_order(self.starts, self.ends)
        return self


class NoGoRule(_BetweenRule):
    """Nothing it applies to is planned then."""

    kind: Literal[Kind.NO_GO] = Kind.NO_GO


class PreferredRule(_BetweenRule):
    """What it applies to is planned then, rather than at another time."""

    kind: Literal[Kind.PREFERRED] = Kind.PREFERRED


class LimitDayRule(_Parameters):
    """
    At most so long a day, or so many tasks, in the whole day or between two times, such as the evening.

    On everything, the time counts planned tasks, the breaks between them and meetings (D85); on a space, an item or a
    mode, only its tasks. On some days alone, or for one week alone, it says nothing of any other.
    """

    kind: Literal[Kind.LIMIT_DAY] = Kind.LIMIT_DAY
    minutes: DayMinutes | None = None
    tasks: Annotated[int, Field(ge=1, le=100)] | None = None
    # Every day when not given
    days: Days | None = None
    starts: TimeOfDay | None = None
    ends: TimeOfDay | None = None
    # The first day of the only week it holds for. Every week when not given
    week: date | None = None

    @property
    def always(self) -> bool:
        """Whether it holds every day, week after week."""
        return self.days is None and self.week is None

    def holds_on(self, day: date) -> bool:
        in_week = self.week is None or self.week <= day < self.week + _WEEK
        return in_week and (self.days is None or day.weekday() in self.days)

    @model_validator(mode="after")
    def _one_limit(self) -> Self:
        if (self.minutes is None) == (self.tasks is None):
            refuse("one_limit", "Give a time or a number of tasks, one of the two")
        if (self.starts is None) != (self.ends is None):
            refuse("whole_range", "A part of the day has a start and an end")
        if self.starts is not None and self.ends is not None:
            in_order(self.starts, self.ends)
        return self


class LimitWeekRule(_Parameters):
    """At most so long a week."""

    kind: Literal[Kind.LIMIT_WEEK] = Kind.LIMIT_WEEK
    minutes: WeekMinutes


class LongestTaskRule(_Parameters):
    """The most of one task in one go."""

    kind: Literal[Kind.LONGEST_TASK] = Kind.LONGEST_TASK
    minutes: DayMinutes


class LongestWithoutBreakRule(_Parameters):
    """After so long at most, a break of at least so long."""

    kind: Literal[Kind.LONGEST_WITHOUT_BREAK] = Kind.LONGEST_WITHOUT_BREAK
    minutes: DayMinutes
    break_minutes: DayMinutes


class BreakPerHourRule(_Parameters):
    """The break each hour of work earns, taken together after longer work."""

    kind: Literal[Kind.BREAK_PER_HOUR] = Kind.BREAK_PER_HOUR
    break_minutes: HourMinutes


Parameters = Annotated[
    HoursRule
    | GapRule
    | NoGoRule
    | LimitDayRule
    | LimitWeekRule
    | LongestTaskRule
    | PreferredRule
    | LongestWithoutBreakRule
    | BreakPerHourRule,
    Field(discriminator="kind"),
]


class OwnWordsRule(_Parameters):
    """
    One no other kind says (tech §3.6): your words, and the script that says so, at the version you said yes to.

    It isn't among `Parameters`, which anyone who adds a rule gives: only a yes on its card makes one.
    """

    kind: Literal[Kind.OWN_WORDS] = Kind.OWN_WORDS
    words: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    script: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,59}$")]
    version: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]


# What a rule there is may say
type AnyParameters = Annotated[Parameters | OwnWordsRule, Field(discriminator="kind")]
_ADAPTER: TypeAdapter[Parameters | OwnWordsRule] = TypeAdapter(AnyParameters)
# The columns of `rules` that hold parameters: a kind's own are filled, the others stay empty
COLUMNS = ("minutes", "tasks", "break_minutes", "days", "starts", "ends", "words", "script", "version", "week")


def to_columns(parameters: Parameters | OwnWordsRule) -> dict[str, Any]:
    """Every column's value; the windows are rows of their own."""
    values = {name: getattr(parameters, name, None) for name in COLUMNS}
    return values | {"days": None if values["days"] is None else list(values["days"])}


def from_columns(kind: str, values: dict[str, Any], windows: list[UUID]) -> Parameters | OwnWordsRule:
    given = {name: value for name, value in values.items() if value is not None}
    return _ADAPTER.validate_python({"kind": Kind(kind), **given} | ({"windows": windows} if windows else {}))


_DAYS = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")


def counted_tasks(number: int) -> str:
    return "1 task" if number == 1 else f"{number} tasks"


def _long(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return " ".join(part for part in (f"{hours} h" if hours else "", f"{rest} min" if rest else "") if part)


def words(parameters: Parameters | OwnWordsRule) -> str:  # noqa: C901, PLR0911 - one line for each kind
    """What the rule says, for Activity."""
    match parameters:
        case HoursRule():
            return "when it can happen"
        case GapRule():
            return f"{_long(parameters.minutes)} free after each"
        case NoGoRule():
            return f"nothing from {parameters.starts:%H:%M} to {parameters.ends:%H:%M}"
        case PreferredRule():
            return f"rather from {parameters.starts:%H:%M} to {parameters.ends:%H:%M}"
        case LimitDayRule():
            most = _long(parameters.minutes) if parameters.minutes else counted_tasks(parameters.tasks or 0)
            days = f" on {', '.join(_DAYS[each] for each in parameters.days)}" if parameters.days else " a day"
            week = f", in the week of {parameters.week.isoformat()}" if parameters.week else ""
            return f"at most {most}{days}{week}"
        case LimitWeekRule():
            return f"at most {_long(parameters.minutes)} a week"
        case LongestTaskRule():
            return f"at most {_long(parameters.minutes)} of a task in one go"
        case LongestWithoutBreakRule():
            return f"a break of {_long(parameters.break_minutes)} after {_long(parameters.minutes)} at most"
        case BreakPerHourRule():
            return f"{_long(parameters.break_minutes)} of break for each hour of work"
        case OwnWordsRule():
            return f'"{parameters.words}"'
