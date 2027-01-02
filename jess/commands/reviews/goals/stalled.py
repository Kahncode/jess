"""
What stalled (features §10): one question each, in a goals review.

- `nothing_serves`: a goal for the year with nothing in it, and nothing that serves it.
- `behind`: a goal for the year that is behind the line to its date.
- `not_moved`: a key result, or a goal in one of these, whose number is where it was as the quarter began.

Not for a goal whose year is over: it ends in this review.
"""

from datetime import date
from uuid import UUID

from jess.commands.goals.common import Method
from jess.commands.goals.standing import Going
from jess.commands.goals.views import Goals
from jess.commands.goals.work import GOALS
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.items.time_boxes import is_quarter
from jess.commands.reviews.asking import About
from jess.commands.reviews.goals.quarters import Quarters, over, yearly


def find_stalled(goals: Goals, quarters: Quarters) -> list[tuple[About, UUID]]:
    """Each goal once, and its key results after it."""
    ends, years = set(over(goals, quarters)), yearly(goals)
    found: dict[UUID, About] = {}
    for each in years:
        begins = goals.items[each].time_box_start
        if each in ends or (begins is not None and begins > quarters.ended_on):
            continue
        if (about := _year_stalled(goals, each)) is not None:
            found[each] = about
        for part in sorted(goals.served.all_for(each) & goals.items.keys()):
            if part not in years and _part_stalled(goals, part, quarters.last):
                found.setdefault(part, About.NOT_MOVED)
    return [(about, each) for each, about in found.items()]


def _year_stalled(goals: Goals, item_id: UUID) -> About | None:
    going = goals.number(item_id).going
    if going is Going.REACHED:
        return None
    if not goals.served.all_for(item_id):
        return About.NOTHING_SERVES
    return About.BEHIND if going is Going.BEHIND else None


def _part_stalled(goals: Goals, item_id: UUID, since: date) -> bool:
    """A key result: an objective for a quarter is looked back on by itself."""
    item = goals.items[item_id]
    if item.preset not in GOALS or item.status not in OPEN_STATUSES or item.state != "active":
        return False
    if is_quarter(item.time_box_start, item.time_box_end) or goals.number(item_id).going is Going.REACHED:
        return False
    return not _moved_since(goals, item_id, since)


def _moved_since(goals: Goals, item_id: UUID, since: date) -> bool:
    known = goals.known.get(item_id)
    if known is None or known.measure.method == Method.DERIVED:
        done = goals.served.work_for(item_id).done_at
        return any(each.astimezone(goals.zone).date() >= since for each in done)
    if not known.readings:
        return False
    before = [each.value for each in known.readings if each.read_at.astimezone(goals.zone).date() < since]
    was = before[-1] if before else known.measure.start
    # Its first reading is news
    return was is None or known.readings[-1].value != was
