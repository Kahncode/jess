"""
`jess update`, in order (tech §1.10, §1.14, §1.18).

Finish or roll back an interrupted update, repair the folders, run the self-check, then install the newest release if
there is one: at once by hand; as the timer runs it, only once the update mode allows it, or the card's yes for that
exact image (`asking`). `--check` only offers it. Each result is told to Jess at the end of the run, and what
the self-check found as soon as it ran (`results`).

Nothing changes before the image is pulled, verified and staged, and the disk checked: a failure there leaves Jess
as it was, never paused. From the pause on, the state file names the phase before each step.
"""

from enum import StrEnum

from jess_host.update import asking, health, results, versions
from jess_host.update.context import Context
from jess_host.update.pause import pause
from jess_host.update.ports import Mode, Release, UpdateError
from jess_host.update.snapshot import check_disk, take
from jess_host.update.state import Attempt, Kind, Phase, timestamp
from jess_host.update.switch import finish, give_up, repair, rollback, switch


class How(StrEnum):
    BY_HAND = "by_hand"  # `jess update`: the newest release, at once, without asking
    SCHEDULED = "scheduled"  # the timer: as the update mode says
    CHECK = "check"  # `jess update --check`: offer the newest release in ask mode; install nothing


def update(context: Context, *, retry_rollback: bool = False, how: How = How.BY_HAND) -> int:
    """Exit code: 0 when Jess runs the newest release it can, healthy and unpaused; 1 otherwise."""
    code = check(context) if how is How.CHECK else _update(context, retry_rollback=retry_rollback, how=how)
    # After a failed rollback Jess is stopped, and each run does nothing until a person recovers it
    if context.state.phase is not Phase.ROLLBACK_FAILED:
        results.send(context)
    return code


def _update(context: Context, *, retry_rollback: bool, how: How) -> int:
    repair(context)
    code = recover(context, retry_rollback=retry_rollback)
    if code is not None:
        return code
    current = _current(context)
    if current is None:
        return 1
    baseline = self_check(context, current)
    if baseline is None:
        return 1
    return install_newer(context, current, baseline, how)


def check(context: Context) -> int:
    """Look for a newer release now, and offer it in ask mode, as the next window would. Install nothing."""
    if context.state.phase is not Phase.IDLE:
        context.instance.journal("An update is under way or needs recovering: run `sudo jess update`", error=True)
        return 1
    current = _current(context)
    return 1 if current is None else install_newer(context, current, [], How.CHECK)


def _current(context: Context) -> Release | None:
    try:
        current = context.instance.current()
    except UpdateError as error:
        context.record(Kind.FAILURE, f"Can't tell which release runs: {error}", error=True)
        return None
    context.state.current = current
    return current


def recover(context: Context, *, retry_rollback: bool) -> int | None:
    """Finish or roll back an update a crash or reboot interrupted. None: nothing left to recover, go on."""
    state = context.state
    if state.phase in {Phase.IDLE, Phase.ROLLBACK_FAILED}:
        return _after_rollback_failed(context, retry_rollback=retry_rollback)
    context.record(Kind.INFO, f"Recovering the update to {context.attempt.target.version}, interrupted ({state.phase})")
    match state.phase:
        case Phase.PAUSING | Phase.SNAPSHOT:
            return _give_up_interrupted(context)
        case Phase.SWITCHING:
            return switch(context)
        case Phase.FINISHING:
            return finish(context) if _wait_running(context, context.attempt.target.version) else 1
        case _:
            return rollback(context)


def _give_up_interrupted(context: Context) -> int | None:
    if not _wait_running(context, context.attempt.previous.version):
        return 1
    give_up(context, "it was interrupted before the snapshot was complete")
    return None if context.state.phase is Phase.IDLE else 1


def _wait_running(context: Context, version: str) -> bool:
    """After a reboot, Docker may still be starting the stack: lift the pause only once it is healthy again."""
    instance = context.instance
    try:
        health.wait_healthy(instance, version, instance.now())
    except UpdateError as error:
        # The phase stays, so the next start tries again
        context.record(Kind.FAILURE, f"Can't lift the pause yet: {error}", error=True)
        return False
    return True


def _after_rollback_failed(context: Context, *, retry_rollback: bool) -> int | None:
    """Only a person restarts a failed rollback, with `--rollback`: until then, Jess stays stopped."""
    if context.state.phase is Phase.IDLE:
        if retry_rollback:
            context.instance.journal("There is no failed rollback to try again")
            return 0
        return None
    if not retry_rollback:
        message = "An earlier rollback failed: Jess stays stopped. `sudo jess status` says how to recover"
        context.instance.journal(message, error=True)
        return 1
    context.record(Kind.INFO, "Trying the rollback again, as asked")
    context.enter(Phase.ROLLING_BACK)
    return rollback(context)


def self_check(context: Context, current: Release) -> list[str] | None:
    """The self-check's failures now: after an update, only a failure not among them counts (tech §1.10)."""
    context.instance.journal("Running the security self-check")
    try:
        found = context.instance.doctor(current.version)
    except UpdateError as error:
        context.record(
            Kind.FAILURE, f"The security self-check couldn't run, so nothing is updated: {error}", error=True
        )
        return None
    failures = health.failures(found)
    if failures:
        context.record(Kind.FAILURE, f"The security self-check fails: {', '.join(failures)}", error=True)
    else:
        context.instance.journal("The security self-check passes")
    results.send_self_check(context, found, failures)
    return failures


def install_newer(context: Context, current: Release, baseline: list[str], how: How) -> int:
    mode = Mode.AUTO if how is How.BY_HAND else asking.mode(context)
    if mode is None:
        return 1
    context.instance.journal("Looking for a newer release")
    try:
        version = _newer(context, current, skip=how is not How.BY_HAND)
    except (UpdateError, ValueError) as error:
        context.record(Kind.FAILURE, f"Can't look for a newer release: {error}", error=True)
        return 1
    if version is None:
        context.store.save(context.state)
        context.instance.journal(f"Jess {current.version} is the newest release to install")
        return 0
    target = _verified(context, current, version)
    return 1 if target is None else _offer_or_install(context, current, target, baseline, how=how, mode=mode)


def _offer_or_install(  # noqa: PLR0913 - the run's facts
    context: Context, current: Release, target: Release, baseline: list[str], *, how: How, mode: Mode
) -> int:
    notes = _notes(context, target)
    if mode is Mode.ASK and (code := asking.ask(context, current, target, notes)) is not None:
        return code
    if how is How.CHECK:
        context.instance.journal(f"{target.version} is ready: it installs in the next update window")
        return 0
    return _install(context, current, target, baseline, notes)


def _newer(context: Context, current: Release, *, skip: bool) -> str | None:
    """The release to install: never one that failed here; by the timer, never one you skipped."""
    passed = [*context.state.failed, *(context.state.skipped if skip else [])]
    return versions.newer(context.instance.tags(current.repository), current.version, passed)


def _verified(context: Context, current: Release, version: str) -> Release | None:
    """The release pulled, by digest, once its signature is checked: only then is it offered or installed (D41)."""
    instance = context.instance
    instance.journal(f"Downloading Jess {version} and checking its signature")
    try:
        check_disk(instance.disk())
        target = instance.pull(current.repository, version)
        instance.verify(target)
    except UpdateError as error:
        _not_installed(context, current, version, str(error))
        return None
    return target


def _notes(context: Context, target: Release) -> str:
    try:
        return asking.plain_notes(context.instance.notes(target))
    except UpdateError as error:
        context.instance.journal(f"{target.version}'s release notes can't be read: {error}", error=True)
        return ""


def _not_installed(context: Context, current: Release, version: str, reason: str) -> None:
    context.record(Kind.FAILURE, f"{version} isn't installed, and Jess wasn't paused: {reason}", error=True)
    results.failed_to_install(context, version, current.version, reason)


def _install(context: Context, current: Release, target: Release, baseline: list[str], notes: str) -> int:
    instance, state = context.instance, context.state
    instance.journal(f"Installing Jess {target.version}, from {current.version}")
    instance.journal(f"Preparing {target.version}'s files and host tools")
    try:
        instance.stage(target)
    except UpdateError as error:
        _not_installed(context, current, target.version, str(error))
        return 1
    state.attempt = Attempt(current, target, timestamp(instance.now()), baseline, notes=notes)
    context.enter(Phase.PAUSING)
    instance.journal("Pausing Jess")
    try:
        interrupted = pause(instance)
        if interrupted:
            context.record(Kind.INFO, f"{interrupted} job(s) still running after the drain's timeout were interrupted")
        context.enter(Phase.SNAPSHOT)
        instance.journal("Taking a snapshot")
        take(context)
    except UpdateError as error:
        return give_up(context, str(error))
    context.enter(Phase.SWITCHING)
    return switch(context)
