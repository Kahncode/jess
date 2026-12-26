"""
The send probe (tech §1.5, §1.18): an account you didn't let send mail has a sign-in that can't.

Jess's broker refuses to send either way. So a token that could is a warning, and no update is undone because of it.
"""

import re

from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context, FactUnavailableError

_CAN_FIX = "Sign in to it again in Settings, Connections. Until then Jess still can't send: its vault refuses to."
_UNSURE_FIX = "Run this again later. If it stays so, test the account in Settings, Connections."


@check("mail-sending", group="security")
def mail_sending(context: Context) -> list[Result]:
    names = (container.name for container in context.jess_containers())
    api = next((name for name in names if re.search(r"[-_]api[-_]\d+$", name)), None)
    if api is None:
        msg = "Jess's api container isn't there: start Jess first"
        raise FactUnavailableError(msg)
    mailboxes = context.host.send_probes(api)
    drafts_only = [each for each in mailboxes if not each.chosen]
    if able := [each.account for each in drafts_only if each.can_send == "yes"]:
        message = f"A sign-in that should only write drafts could also send mail: {', '.join(able)}."
        return [Result("mail-sending", Status.WARNING, message, _CAN_FIX)]
    if unsure := [each.account for each in drafts_only if each.can_send != "no"]:
        message = f"I couldn't check whether a sign-in could send mail: {', '.join(unsure)}."
        return [Result("mail-sending", Status.WARNING, message, _UNSURE_FIX)]
    message = f"No sign-in can send mail without your choice: {len(drafts_only)} of {len(mailboxes)} mailboxes tried."
    return [Result("mail-sending", Status.PASS, message)]
