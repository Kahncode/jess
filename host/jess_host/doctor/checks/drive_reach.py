"""
What Jess may reach in your Drive (tech §1.5, §5.1, §1.18): the broker refuses the rest, whatever `jess` asks.

The rules are tried in the `secrets` container, by the code the broker runs, without a request to Google.
"""

from jess_host.doctor.checks.calendar_writes import BROKEN_FIX
from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context


@check("drive-reach", group="security")
def drive_reach(context: Context) -> list[Result]:
    rules = context.host.drive_rules(context.container_of("secrets"))
    if broken := [name for name, holds in rules.items() if not holds]:
        message = f"The broker's rules for your Drive don't hold: {', '.join(broken)}."
        return [Result("drive-reach", Status.FAILURE, message, BROKEN_FIX)]
    message = f"No file outside what you chose is reached, and none is shared or deleted without your yes: {len(rules)} rules tried."
    return [Result("drive-reach", Status.PASS, message)]
