"""
Each update's result, for Jess (tech §1.10): a line in Activity and a row of the Updates history.

A result waits in the state until Jess has it, so one Jess missed while down is sent at the next run. Jess records each
once, by its id, so a result sent twice, such as when the answer was lost on the way, still shows once.

What the self-check found is sent at each run instead, and never waits: the next run finds it again.
"""

from collections.abc import Mapping, Sequence

from jess_host.update.context import Context
from jess_host.update.ports import Checked, UpdateError
from jess_host.update.state import timestamp

# What Jess takes (jess/commands/updates/self_check.py)
_FAILURES, _ID_LENGTH, _MESSAGE_LENGTH = 100, 200, 2000


def send(context: Context) -> None:
    """Send the results Jess hasn't had, oldest first; stop at the first it can't take, to try again next run."""
    state, instance = context.state, context.instance
    if not state.unreported:
        return
    while state.unreported:
        try:
            instance.report(state.unreported[0])
        except UpdateError as error:
            instance.journal(f"Jess will be told of {len(state.unreported)} result(s) at the next run: {error}")
            break
        state.unreported = state.unreported[1:]
        context.store.save(state)
    context.store.save(state)


def failed_to_install(context: Context, version: str, before: str, reason: str) -> None:
    """A release that couldn't be installed before any pause: Jess is told once, not at every run."""
    if context.state.reported_failure == version:
        return
    context.state.reported_failure = version
    context.tell("failed", version, before, "", reason)


def send_self_check(context: Context, results: Mapping[str, Checked], failures: Sequence[str]) -> None:
    """Tell Jess which checks fail, or that none does (tech §1.18). If it can't take it, the update goes on."""
    instance = context.instance
    failed = [
        {
            "id": each[:_ID_LENGTH],
            "message": (results[each].message or each)[:_MESSAGE_LENGTH],
            "made": results[each].made,
        }
        for each in failures[:_FAILURES]
    ]
    try:
        instance.report_self_check({"failures": failed, "happened_at": timestamp(instance.now())})
    except UpdateError as error:
        instance.journal(f"Jess will be told what the self-check found at the next run: {error}")
