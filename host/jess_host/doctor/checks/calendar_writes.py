"""
Where Jess may write in your calendars (tech §5.1, §1.18): the broker refuses the rest, whatever `jess` asks.

The rules are tried in the `secrets` container, by the code the broker runs, without a request to Google.
"""

import re

from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context, FactUnavailableError

_FIX = "Go back to the release before with `sudo jess update --rollback`, and report it: this release has a bug."


@check("calendar-writes", group="security")
def calendar_writes(context: Context) -> list[Result]:
    names = (container.name for container in context.jess_containers())
    secrets = next((name for name in names if re.search(r"[-_]secrets[-_]\d+$", name)), None)
    if secrets is None:
        msg = "Jess's secrets container isn't there: start Jess first"
        raise FactUnavailableError(msg)
    rules = context.host.write_rules(secrets)
    if broken := [name for name, holds in rules.items() if not holds]:
        message = f"The broker's rules for writing to your calendars don't hold: {', '.join(broken)}."
        return [Result("calendar-writes", Status.FAILURE, message, _FIX)]
    message = f"By itself, Jess can write only its own events, without guests, and yours only as you allowed: {len(rules)} rules tried."
    return [Result("calendar-writes", Status.PASS, message)]
