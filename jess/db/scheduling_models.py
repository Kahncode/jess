"""
When things may happen (features §7; tech §3.6, §3.10): your windows, the other side's opening hours, and your rules.

- `windows`: named parts of your week, each in a time-zone mode; `opening_hours`: the other side's, of a place, an
  item, a mode or a person, always in a time zone of its own. The ranges of both are in `time_ranges`.
- `rules`: every scheduling rule, one row each, with typed parameters, a strength and what it applies to. The windows
  and days something may happen in are a rule too, of the kind `hours`, with its windows in `rule_windows`. What those
  in your own words answered is kept in `rule_answers`.
- `travel_rules`: how you get around (tech §3.7), one row, written by its first change.
"""

from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    Time,
    UniqueConstraint,
    Uuid,
    false,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

_MODES = "('deep', 'quick', 'call', 'email', 'errand', 'admin', 'social')"
WINDOW_CHECKS = {
    "name": "name = btrim(name) AND length(name) BETWEEN 1 AND 60",
    "zone_mode": "zone_mode IN ('follows_me', 'fixed')",
    "time_zone": "(zone_mode = 'fixed') = (time_zone IS NOT NULL) AND length(time_zone) BETWEEN 1 AND 64",
}
OPENING_CHECKS = {
    "of": "num_nonnulls(place_id, item_id, mode, person_id) = 1",
    "mode": f"mode IN {_MODES}",
    "time_zone": "length(time_zone) BETWEEN 1 AND 64",
    "claimed_by": "claimed_by IS NULL OR (person_id IS NOT NULL AND length(claimed_by) BETWEEN 1 AND 300)",
}
RANGE_CHECKS = {
    "of": "num_nonnulls(window_id, opening_hours_id) = 1",
    "day": "num_nonnulls(weekday, on_date) = 1 AND weekday BETWEEN 0 AND 6",
    # Only a date may have no time at all: nothing that day
    "closed": "(starts IS NULL) = (ends IS NULL) AND (starts IS NOT NULL OR on_date IS NOT NULL)",
    # An end at 00:00 is the day's end
    "range": "starts < ends OR ends = '00:00'",
}
# The parameters of each kind: those it needs, then those it may have. Any other stays empty
_PARAMETERS = {
    "hours": ((), ("days",)),
    "gap": (("minutes",), ()),
    "no_go": (("starts", "ends"), ("days",)),
    "limit_day": ((), ("minutes", "tasks", "days", "starts", "ends", "week")),
    "limit_week": (("minutes",), ()),
    "longest_task": (("minutes",), ()),
    "preferred": (("starts", "ends"), ("days",)),
    "longest_without_break": (("minutes", "break_minutes"), ()),
    "break_per_hour": (("break_minutes",), ()),
    "own_words": (("words", "script", "version"), ()),
}
_COLUMNS = ("minutes", "tasks", "break_minutes", "days", "starts", "ends", "words", "script", "version", "week")
# One of each for what it applies to: a second would contradict the first
SINGLE_KINDS = ("hours", "gap", "limit_week", "longest_task", "longest_without_break", "break_per_hour")


def _parameters() -> str:
    whens = []
    for kind, (needed, allowed) in _PARAMETERS.items():
        parts = [f"{name} IS NOT NULL" for name in needed]
        parts += [f"{name} IS NULL" for name in _COLUMNS if name not in {*needed, *allowed}]
        if kind == "limit_day":
            parts.append("num_nonnulls(minutes, tasks) = 1")
        whens.append(f"WHEN '{kind}' THEN {' AND '.join(parts)}")
    return f"CASE kind {' '.join(whens)} ELSE false END"


RULE_CHECKS = {
    "strength": "strength IN ('always', 'ask_first', 'when_possible')",
    "applies_to": "num_nonnulls(space_id, item_id, mode) <= 1",
    "mode": f"mode IN {_MODES}",
    "parameters": _parameters(),
    "minutes": "minutes BETWEEN 1 AND CASE kind WHEN 'limit_week' THEN 10080 ELSE 1440 END",
    "tasks": "tasks BETWEEN 1 AND 100",
    # Of an hour, for the break each hour of work earns
    "break_minutes": "break_minutes BETWEEN 1 AND CASE kind WHEN 'break_per_hour' THEN 60 ELSE 1440 END",
    "days": "days <@ ARRAY[0,1,2,3,4,5,6]::smallint[] AND cardinality(days) BETWEEN 1 AND 7",
    "range": "(starts IS NULL) = (ends IS NULL) AND (starts < ends OR ends = '00:00')",
    "words": "length(words) BETWEEN 1 AND 200",
    "script": "script ~ '^[a-z][a-z0-9_]{0,59}$'",
    "version": "version ~ '^[0-9a-f]{40}$'",
    # Any other is removed instead
    "is_on": "is_on OR kind = 'own_words'",
}

_TRAVEL_MODES = "('bike', 'transit', 'driving', 'walking', 'taxi')"
TRAVEL_CHECKS = {
    "modes": f"city_mode IN {_TRAVEL_MODES} AND away_mode IN {_TRAVEL_MODES}",
    "distances": "city_radius_km BETWEEN 1 AND 100 AND city_mode_up_to_km BETWEEN 1 AND 100 AND walking_up_to_km BETWEEN 0 AND 20",
    "buffers": "taxi_pickup_minutes BETWEEN 0 AND 120 AND bike_parking_minutes BETWEEN 0 AND 120",
}


def _checks(checks: dict[str, str]) -> tuple[CheckConstraint, ...]:
    return tuple(CheckConstraint(check, name=name) for name, check in checks.items())


def _revision_column() -> Mapped[int]:
    """
    One more with each change of the hours or the parameters, some of which are rows of their own.

    So a later change always writes a value the earlier one wrote, and undoing the earlier one is refused (D53): its
    rows alone, put back among the later ones, could make hours or a rule nobody set.
    """
    return mapped_column(Integer, server_default=text("1"))


class Window(Base):
    """A named part of your week, such as work hours. Follows me: at these hours wherever you are (tech §3.10)."""

    __tablename__ = "windows"
    __table_args__ = (
        *_checks(WINDOW_CHECKS),
        Index("uq_windows_user_id_lower_name", "user_id", text("lower(name)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    zone_mode: Mapped[str] = mapped_column(Text)
    time_zone: Mapped[str | None] = mapped_column(Text)
    # For work: when work ends, and the work week, are read from these (`jess.commands.routines.hours`)
    work: Mapped[bool] = mapped_column(Boolean, server_default=false())
    revision: Mapped[int] = _revision_column()
    created_at: Mapped[datetime] = created_at_column()


class OpeningHours(Base):
    """
    When a place, a person, or whoever an item or a mode of work needs, can be reached, in their time zone.

    A person's may be `claimed_by` a source from outside: beside those that count, and never read as such.
    """

    __tablename__ = "opening_hours"
    __table_args__ = (
        *_checks(OPENING_CHECKS),
        UniqueConstraint("user_id", "place_id"),
        UniqueConstraint("user_id", "item_id"),
        UniqueConstraint("user_id", "mode"),
        Index("uq_opening_hours_person_id", "person_id", unique=True, postgresql_where=text("claimed_by IS NULL")),
        Index(
            "uq_opening_hours_person_id_claimed",
            "person_id",
            unique=True,
            postgresql_where=text("claimed_by IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    place_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("places.id"))
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id"))
    mode: Mapped[str | None] = mapped_column(Text)
    person_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("people.id"))
    claimed_by: Mapped[str | None] = mapped_column(Text)
    # A person's: the day you gave or confirmed them, or their source claimed them
    said_on: Mapped[date | None] = mapped_column(Date)
    time_zone: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = _revision_column()
    created_at: Mapped[datetime] = created_at_column()


class TimeRange(Base):
    """
    From one local time to another, each week on a weekday (0 is Monday), or on one date.

    A date's ranges replace its weekday's; one with no times is a date with none.
    """

    __tablename__ = "time_ranges"
    __table_args__ = _checks(RANGE_CHECKS)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    window_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("windows.id"), index=True)
    opening_hours_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("opening_hours.id"), index=True)
    weekday: Mapped[int | None] = mapped_column(SmallInteger)
    on_date: Mapped[date | None] = mapped_column(Date)
    starts: Mapped[time | None] = mapped_column(Time)
    ends: Mapped[time | None] = mapped_column(Time)


class SchedulingRule(Base):
    """One rule (table `rules`): on a space, an item and all under it, a mode, or everything when none is named."""

    __tablename__ = "rules"
    __table_args__ = (
        *_checks(RULE_CHECKS),
        Index(
            "uq_rules_single",
            "user_id",
            "kind",
            "space_id",
            "item_id",
            "mode",
            unique=True,
            postgresql_where=text(f"kind IN {SINGLE_KINDS}"),
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    strength: Mapped[str] = mapped_column(Text)
    space_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("spaces.id"), index=True)
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id"), index=True)
    mode: Mapped[str | None] = mapped_column(Text)
    minutes: Mapped[int | None] = mapped_column(Integer)
    tasks: Mapped[int | None] = mapped_column(Integer)
    break_minutes: Mapped[int | None] = mapped_column(Integer)
    # Weekdays, 0 is Monday
    days: Mapped[list[int] | None] = mapped_column(ARRAY(SmallInteger))
    starts: Mapped[time | None] = mapped_column(Time)
    ends: Mapped[time | None] = mapped_column(Time)
    # The first day of the only week a day's limit holds for
    week: Mapped[date | None] = mapped_column(Date)
    # One in your own words: what you said, the script of the library that says so, and the version of it you said yes
    # to, by the id git gives its content. A later change to the script isn't the rule until you say yes to it
    words: Mapped[str | None] = mapped_column(Text)
    script: Mapped[str | None] = mapped_column(Text)
    version: Mapped[str | None] = mapped_column(Text)
    is_on: Mapped[bool] = mapped_column(Boolean, server_default=true())
    revision: Mapped[int] = _revision_column()
    created_at: Mapped[datetime] = created_at_column()


class RuleAnswer(Base):
    """
    What one of your rules in your own words said of a week, kept so that the same week isn't asked about again.

    `digest`: of the rule's version and all it was given but the tasks. `answers`: by the digest of what is said of each
    task. Bookkeeping, checked again when it is read (`jess.commands.planning.own_answers`).
    """

    __tablename__ = "rule_answers"
    __table_args__ = (
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),
        CheckConstraint("jsonb_typeof(answers) = 'object'", name="answers"),
    )

    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), primary_key=True)
    digest: Mapped[str] = mapped_column(Text, primary_key=True)
    answers: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_column()


class RuleWindow(Base):
    """One of the windows a rule of the kind `hours` allows."""

    __tablename__ = "rule_windows"
    __table_args__ = (UniqueConstraint("rule_id", "window_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    rule_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("rules.id"))
    window_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("windows.id"), index=True)


class TravelRulesRow(Base):
    """How you get around, and the time each way takes beside the route itself."""

    __tablename__ = "travel_rules"
    __table_args__ = _checks(TRAVEL_CHECKS)

    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), primary_key=True)
    city_mode: Mapped[str] = mapped_column(Text)
    away_mode: Mapped[str] = mapped_column(Text)
    city_radius_km: Mapped[int] = mapped_column(Integer)
    city_mode_up_to_km: Mapped[int] = mapped_column(Integer)
    walking_up_to_km: Mapped[int] = mapped_column(Integer)
    taxi_pickup_minutes: Mapped[int] = mapped_column(Integer)
    bike_parking_minutes: Mapped[int] = mapped_column(Integer)
