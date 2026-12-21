"""
Each update's result, for Jess (tech §1.10): a line in Activity and a row of the Updates history.

A result waits in the state until Jess has it, so one Jess missed while down is sent at the next run. Jess records each
once, by its id, so a result sent twice, such as when the answer was lost on the way, still shows once.
"""

from jess_host.update.context import Context
from jess_host.update.ports import UpdateError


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
