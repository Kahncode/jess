"""
The send probe (tech §1.5, §1.18): an account you didn't let send mail has a sign-in that can't.

Jess's broker refuses to send either way, but a token that could is more than you allowed: a failure. No release gives a
token a permission, so it undoes no update (`jess_host.update.health`). One that couldn't be tried is a warning.
"""

from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context

_CAN_FIX = "Sign in to it again in Settings, Connections. Until then Jess still can't send: its vault refuses to."
_UNSURE_FIX = "Run this again later. If it stays so, test the account in Settings, Connections."


@check("mail-sending", group="security")
def mail_sending(context: Context) -> list[Result]:
    mailboxes = context.host.send_probes(context.container_of("api"))
    drafts_only = [each for each in mailboxes if not each.chosen]
    if able := [each.account for each in drafts_only if each.can_send == "yes"]:
        message = f"A sign-in that should only write drafts could also send mail: {', '.join(able)}."
        return [Result("mail-sending", Status.FAILURE, message, _CAN_FIX)]
    if unsure := [each.account for each in drafts_only if each.can_send != "no"]:
        message = f"I couldn't check whether a sign-in could send mail: {', '.join(unsure)}."
        return [Result("mail-sending", Status.WARNING, message, _UNSURE_FIX)]
    message = f"No sign-in can send mail without your choice: {len(drafts_only)} of {len(mailboxes)} mailboxes tried."
    return [Result("mail-sending", Status.PASS, message)]
