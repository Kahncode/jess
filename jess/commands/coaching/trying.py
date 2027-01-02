"""The one thing a yes to the coaching's question does: a day's limit for one week alone, or an objective for it."""

from dataclasses import dataclass
from datetime import date

from jess.commands.items.common import ItemRef, Mode
from jess.commands.planning.offer_words import length_words
from jess.commands.planning.saying import DAYS, named
from jess.commands.scheduling.kinds import LimitDayRule, Strength, counted_tasks
from jess.commands.scheduling.rules import NewRule
from jess.commands.scheduling.scope import Scope

# As the app names the kinds of work (web/src/routes/rules/words.ts)
MODES = {
    Mode.DEEP: "Deep work",
    Mode.QUICK: "Quick tasks",
    Mode.CALL: "Calls",
    Mode.EMAIL: "Email",
    Mode.ERRAND: "Errands",
    Mode.ADMIN: "Admin",
    Mode.SOCIAL: "Social",
}


@dataclass(frozen=True)
class Try:
    """One of the two."""

    week: date
    rule: NewRule | None = None
    item: ItemRef | None = None
    # The item's title is someone else's words
    untrusted: bool = False

    @property
    def text(self) -> str:
        """The question, which code writes. Its week is beside it."""
        if self.rule is None:
            assert self.item is not None  # noqa: S101 - one of the two
            return f"Make {named(self.item.title)} an objective of that week?"
        limit, mode = self.rule.parameters, self.rule.applies_to.mode
        assert isinstance(limit, LimitDayRule)  # noqa: S101 - `limit_for` makes no other
        most = length_words(limit.minutes) if limit.minutes else counted_tasks(limit.tasks or 0)
        when = f"on {DAYS[limit.days[0]]}" if limit.days else "a day"
        return f"{f'{MODES[mode]}: plan' if mode else 'Plan'} at most {most} {when} that week?"


def limit_for(
    week: date,
    *,
    tasks: int | None = None,
    minutes: int | None = None,
    weekday: int | None = None,
    mode: Mode | None = None,
) -> Try:
    """Broken only with your yes: one followed when possible would change little."""
    days = None if weekday is None else (weekday,)
    limit = LimitDayRule(minutes=minutes, tasks=tasks, days=days, week=week)
    return Try(week, rule=NewRule(parameters=limit, strength=Strength.ASK_FIRST, applies_to=Scope(mode=mode)))
