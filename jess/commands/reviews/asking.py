"""What a review asks about a loose end, or about a goal that stalled, and what you can say to it."""

from enum import StrEnum


class About(StrEnum):
    """Stored: never rename one."""

    NO_STEP = "no_step"
    NEVER = "never"
    IN_THE_WAY = "in_the_way"
    # Of a goal: its number, which only you know
    NUMBER = "number"
    # In a goals review: what stalled
    NOTHING_SERVES = "nothing_serves"
    BEHIND = "behind"
    NOT_MOVED = "not_moved"


STALLED = (About.NOTHING_SERVES, About.BEHIND, About.NOT_MOVED)


class LooseEndSaid(StrEnum):
    """Stored: never rename one."""

    # Of a project
    WAIT = "wait"
    STEP = "step"
    DONE = "done"
    # Of what you never get to
    NEXT_WEEK = "next_week"
    NOT_NEXT_WEEK = "not_next_week"
    LEAVE_ALONE = "leave_alone"
    # Of what is in its way
    FIRST_STEP = "first_step"
    AVOIDING = "avoiding"
    SOMETHING_ELSE = "something_else"
    # Of a number: what it is
    SAID = "said"
    # Of a goal that stalled: it is dropped
    GIVE_UP = "give_up"


ANSWERS = {
    About.NO_STEP: (LooseEndSaid.WAIT, LooseEndSaid.STEP, LooseEndSaid.DONE),
    About.NEVER: (LooseEndSaid.NEXT_WEEK, LooseEndSaid.NOT_NEXT_WEEK, LooseEndSaid.LEAVE_ALONE),
    About.IN_THE_WAY: (
        LooseEndSaid.FIRST_STEP,
        LooseEndSaid.AVOIDING,
        LooseEndSaid.SOMETHING_ELSE,
        LooseEndSaid.LEAVE_ALONE,
    ),
    About.NUMBER: (LooseEndSaid.SAID, LooseEndSaid.WAIT),
} | dict.fromkeys(STALLED, (LooseEndSaid.STEP, LooseEndSaid.WAIT, LooseEndSaid.GIVE_UP))
