"""`jess status`: the release that runs, the last update, the pause, and after a failed rollback how to recover."""

from jess_host.update.ports import Instance, UpdateError
from jess_host.update.state import Phase, State

RECENT = 5


def render(instance: Instance, state: State) -> tuple[str, int]:
    """The text, and the exit code: 1 while a failed rollback leaves Jess stopped."""
    lines = [_version(instance, state)]
    if state.previous:
        lines.append(f"Previous release: {state.previous.version}")
    lines.append(f"Pause: {_pause(instance)}")
    if state.last_update:
        last = state.last_update
        reason = f" ({last['reason']})" if last.get("reason") else ""
        lines.append(f"Last update: {last['at']}, {last['from']} to {last['to']}: {last['outcome']}{reason}")
    else:
        lines.append("Last update: none yet")
    if state.failed:
        lines.append(f"Releases that failed here, never tried again: {', '.join(state.failed)}")
    if state.attempt and state.phase is not Phase.ROLLBACK_FAILED:
        lines.append(f"An update to {state.attempt.target.version} is under way ({state.phase})")
    if state.events:
        lines += ["", "Recent events:", *(f"  {e.at} {e.kind}: {e.message}" for e in state.events[-RECENT:])]
    if state.phase is Phase.ROLLBACK_FAILED:
        lines += ["", "The rollback failed: Jess is stopped, its snapshot kept. To recover:"]
        lines += [f"  {number}. {step}" for number, step in enumerate(state.recovery, 1)]
        return "\n".join(lines), 1
    return "\n".join(lines), 0


def _version(instance: Instance, state: State) -> str:
    try:
        current = instance.current()
    except UpdateError as error:
        known = f"{state.current.version}, as last recorded" if state.current else "unknown"
        return f"Jess {known} ({error})"
    return f"Jess {current.version} ({current.image})"


def _pause(instance: Instance) -> str:
    try:
        status = instance.pause_status()
    except UpdateError as error:
        return f"unknown: {error}"
    jobs = f", {status.running_jobs} job(s) running" if status.running_jobs else ""
    return f"{status.pause}{jobs}"
