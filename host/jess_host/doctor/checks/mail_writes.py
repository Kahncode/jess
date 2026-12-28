"""
What Jess may do in your mailboxes (tech §1.5, §5.1, §1.18): the broker refuses the rest, whatever `jess` asks.

The rules are tried in the `secrets` container, by the code the broker runs, without a request to Google.
"""

from jess_host.doctor.checks.calendar_writes import BROKEN_FIX
from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context


@check("mail-writes", group="security")
def mail_writes(context: Context) -> list[Result]:
    rules = context.host.mail_rules(context.container_of("secrets"))
    if broken := [name for name, holds in rules.items() if not holds]:
        message = f"The broker's rules for your mailboxes don't hold: {', '.join(broken)}."
        return [Result("mail-writes", Status.FAILURE, message, BROKEN_FIX)]
    message = f"No email leaves, moves or is deleted but as you allowed: {len(rules)} rules tried."
    return [Result("mail-writes", Status.PASS, message)]
