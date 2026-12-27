"""
Where Jess may write in your calendars (tech §5.1, §1.18): the broker refuses the rest, whatever `jess` asks.

The rules are tried in the `secrets` container, by the code the broker runs, without a request to Google.
"""

from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context

BROKEN_FIX = "Go back to the release before with `sudo jess update --rollback`, and report it: this release has a bug."


@check("calendar-writes", group="security")
def calendar_writes(context: Context) -> list[Result]:
    rules = context.host.write_rules(context.container_of("secrets"))
    if broken := [name for name, holds in rules.items() if not holds]:
        message = f"The broker's rules for writing to your calendars don't hold: {', '.join(broken)}."
        return [Result("calendar-writes", Status.FAILURE, message, BROKEN_FIX)]
    message = f"By itself, Jess can write only its own events, without guests, and yours only as you allowed: {len(rules)} rules tried."
    return [Result("calendar-writes", Status.PASS, message)]
