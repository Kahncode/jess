"""The rules of time off in plain words, written by code from the rules themselves (features §7b)."""

from collections.abc import Iterable, Mapping

from jess.commands.decisions.templates import Fact
from jess.commands.items.common import Mode
from jess.commands.time_off.rules import AllowedWindow, DailyHours, ExceptionKind, TimeOffRules
from jess.db.notification_models import NotificationKind

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MODES = {
    Mode.DEEP: "deep work",
    Mode.QUICK: "quick tasks",
    Mode.CALL: "calls",
    Mode.EMAIL: "email",
    Mode.ERRAND: "errands",
    Mode.ADMIN: "admin",
    Mode.SOCIAL: "time with people",
}
_REACHES = {
    NotificationKind.DECISION: "decisions that can't wait",
    NotificationKind.FAILURE: "failures",
    NotificationKind.ASKED: "reminders you asked for",
    NotificationKind.CHECK_IN: "your briefs and wraps",
    NotificationKind.TOGETHER: "tasks you do with me",
}
_LENGTH = 200


def rule_facts(rules: TimeOffRules, routines: Mapping[str, str]) -> list[Fact]:
    """`routines`: the names by id."""
    found = [_fact(_hours(each), "Nothing") for each in rules.blocked]
    found += [_fact(_hours(each), _allowed(each)) for each in rules.allowed]
    found.append(_fact("Any other time", "Nothing is planned"))
    found += [_fact(_capital(each.words), _may_ask(each)) for each in rules.exceptions]
    found.append(_fact("Can reach you", _capital(_listed(_REACHES[each] for each in rules.notifications)) or "Nothing"))
    for label, ids in (("Paused", rules.routines.paused), ("Goes on", rules.routines.running)):
        if ids:
            found.append(_fact(label, _listed(routines.get(str(each), "one that is gone") for each in ids)))
    return found


def _fact(label: str, value: str) -> Fact:
    return Fact(label=_cut(label), value=_cut(value))


def _cut(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _LENGTH else f"{text[: _LENGTH - 1].rstrip()}…"


def _hours(each: DailyHours) -> str:
    days = f", {_listed(_DAYS[day] for day in sorted(set(each.days)))}" if each.days else ""
    return f"{each.starts:%H:%M} to {each.ends:%H:%M}{days}"


def _allowed(each: AllowedWindow) -> str:
    what = _capital(_listed(_MODES[mode] for mode in each.modes)) or "Tasks"
    limits = [f"{length(each.longest_task)} each at most"] if each.longest_task else []
    limits += [f"{length(each.minutes_a_day)} a day together"] if each.minutes_a_day else []
    return ", ".join([what, *limits])


def _may_ask(each: ExceptionKind) -> str:
    modes = f" ({_listed(_MODES[mode] for mode in each.modes)})" if each.modes else ""
    return f"Only urgent ones{modes}, and I ask you first" if each.urgent_only else f"I ask you first{modes}"


def length(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return f"{rest} min" if not hours else f"{hours} h {rest:02}" if rest else f"{hours} h"


def _listed(names: Iterable[str]) -> str:
    found = list(names)
    return " and ".join(found) if len(found) < 3 else f"{', '.join(found[:-1])} and {found[-1]}"  # noqa: PLR2004


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]
