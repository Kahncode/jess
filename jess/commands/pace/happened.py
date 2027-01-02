"""
What happened to a finished task, and where its planned times went (tech §3.8, §3.9). Pure.

A planned time that slipped was no work, whatever took its place. But for the last one of a task ticked soon after:
it was done then, and ticked late.
"""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import NamedTuple
from uuid import UUID

from jess.commands.items.common import Mode, Took

_TICKED_LATE = timedelta(hours=24)


class What(StrEnum):
    DONE = "done"
    SLIPPED = "slipped"
    # It slipped, and an event had taken its place
    EVENT = "event"
    MEETINGS = "meetings"
    # A space was off: nothing is learned from the day
    OFF = "off"


@dataclass(frozen=True)
class Task:
    """What is known of the item itself."""

    id: UUID
    mode: Mode | None
    project_id: UUID | None
    said: int | None
    splittable: bool


class Time(NamedTuple):
    """A planned time that is over, or that the task was finished in."""

    block_id: UUID
    item_id: UUID
    starts_at: datetime
    ends_at: datetime
    # None: it isn't known to have slipped
    slipped: What | None = None

    @property
    def minutes(self) -> int:
        return _minutes(self.starts_at, self.ends_at)


@dataclass(frozen=True)
class Finish:
    """A task done, or one occurrence of it: after the one before."""

    task: Task
    done_at: datetime
    after: datetime | None = None
    took: Took | None = None


@dataclass(frozen=True)
class Happened:
    finish: Finish
    worked: tuple[Time, ...]
    slipped: tuple[Time, ...]
    planned: int
    spent: int

    @property
    def at(self) -> datetime:
        """When it was worked on last."""
        return self.worked[-1].starts_at if self.worked else self.finish.done_at

    def share(self, time: Time) -> int | None:
        """Of what was said, for one of the times it took."""
        said = self.finish.task.said
        return None if said is None else round(said * time.minutes / max(1, sum(each.minutes for each in self.worked)))


def _minutes(starts_at: datetime, ends_at: datetime) -> int:
    return max(0, round((ends_at - starts_at).total_seconds() / 60))


def what_happened(finish: Finish, times: Iterable[Time]) -> Happened:
    """`times`: those of its item."""
    mine = sorted(
        (
            each
            for each in times
            if each.starts_at < finish.done_at and (finish.after is None or each.starts_at > finish.after)
        ),
        key=lambda each: each.starts_at,
    )
    if mine and mine[-1].slipped and finish.done_at <= mine[-1].ends_at + _TICKED_LATE:
        mine[-1] = mine[-1]._replace(slipped=None)
    worked = tuple(each for each in mine if not each.slipped)
    planned = sum(each.minutes for each in worked)
    spent = sum(_minutes(each.starts_at, min(each.ends_at, finish.done_at)) for each in worked)
    return Happened(finish, worked, tuple(each for each in mine if each.slipped), planned, min(spent, planned))


def unfinished(
    times: Sequence[Time], finished: Collection[Happened], tasks: Collection[Task]
) -> list[tuple[Time, What]]:
    """
    Where the times of no finish went: slipped, or work on a task that goes on, as its next plan counts them.

    One that is neither isn't known yet.
    """
    settled = {(each.block_id, each.starts_at) for one in finished for each in (*one.worked, *one.slipped)}
    goes_on = {each.id for each in tasks if each.splittable}
    found = []
    for each in times:
        if (each.block_id, each.starts_at) in settled:
            continue
        if each.slipped or each.item_id in goes_on:
            found.append((each, each.slipped or What.DONE))
    return found
