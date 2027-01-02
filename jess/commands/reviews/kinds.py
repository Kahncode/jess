"""The two reviews: the weekly one, and the goals review every three months. What is the same in both is written once."""

from datetime import date
from enum import StrEnum
from typing import NamedTuple

from jess.commands.items.time_boxes import nearest_quarter
from jess.commands.routines.spec import Shipped
from jess.db.review_models import Review


class ReviewKind(StrEnum):
    """Stored: never rename one."""

    WEEKLY = "weekly"
    GOALS = "goals"


class _Words(NamedTuple):
    shipped: Shipped
    # Its event, and how a sentence names it
    title: str
    # The card's line, and what skipping it says
    line: str
    skip: str
    # There is one already
    there: str


_WORDS = {
    ReviewKind.WEEKLY: _Words(
        Shipped.WEEKLY_REVIEW,
        "Weekly review",
        "Last week, the loose ends, then the objectives and the plan of next week. You can stop and go on later.",
        "Skip this week",
        "That week has its review already",
    ),
    ReviewKind.GOALS: _Words(
        Shipped.GOALS_REVIEW,
        "Goals review",
        "Your year, how last quarter went, what stalled, then next quarter's objectives. You can stop and go on later.",
        "Skip this quarter",
        "This time has its review already",
    ),
}


def words_of(kind: ReviewKind) -> _Words:
    return _WORDS[kind]


def name_of(kind: ReviewKind) -> str:
    """In a sentence: "weekly review"."""
    return _WORDS[kind].title.lower()


def quarter_name(quarter: date) -> str:
    return f"Q{quarter.month // 3 + 1} {quarter.year}"


def said(review: Review) -> str:
    """Which one it is: "weekly review for the week of 2027-01-04", "goals review for Q1 2027"."""
    kind = ReviewKind(review.kind)
    if kind is ReviewKind.WEEKLY:
        return f"{name_of(kind)} for the week of {review.week.isoformat()}"
    return f"{name_of(kind)} for {quarter_name(nearest_quarter(review.for_day))}"
