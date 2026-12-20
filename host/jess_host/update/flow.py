"""
`jess update`, in order (tech §1.10, §1.14, §1.18).

Finish or roll back an interrupted update, repair the folders, run the self-check, then install the newest release if
there is one.

Nothing changes before the image is pulled, verified and staged, and the disk checked: a failure there leaves Jess
as it was, never paused. From the pause on, the state file names the phase before each step.
"""

from jess_host.update import health, versions
from jess_host.update.context import Context
from jess_host.update.pause import pause
from jess_host.update.ports import Release, UpdateError
from jess_host.update.snapshot import check_disk, take
from jess_host.update.state import Attempt, Kind, Phase, timestamp
from jess_host.update.switch import finish, give_up, rollback, switch


def update(context: Context, *, retry_rollback: bool = False) -> int:
    """Exit code: 0 when Jess runs the newest release it can, healthy and unpaused; 1 otherwise."""
    repair(context)
    code = recover(context, retry_rollback=retry_rollback)
    if code is not None:
        return code
    try:
        current = context.instance.current()
    except UpdateError as error:
        context.record(Kind.FAILURE, f"Can't tell which release runs: {error}", error=True)
        return 1
    context.state.current = current
    baseline = self_check(context, current)
    if baseline is None:
        return 1
    return install_newer(context, current, baseline)


def repair(context: Context) -> None:
    try:
        fixed = context.instance.repair_folders()
    except UpdateError as error:
        context.record(Kind.FAILURE, f"Can't check the folders' owners and modes: {error}", error=True)
        return
    for line in fixed:
        context.record(Kind.REPAIR, f"Repaired: {line}", error=True)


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
    try:
        results = context.instance.doctor(current.version)
    except UpdateError as error:
        context.record(
            Kind.FAILURE, f"The security self-check couldn't run, so nothing is updated: {error}", error=True
        )
        return None
    failures = health.failures(results)
    if failures:
        context.record(Kind.FAILURE, f"The security self-check fails: {', '.join(failures)}", error=True)
    else:
        context.instance.journal("The security self-check passes")
    return failures


def install_newer(context: Context, current: Release, baseline: list[str]) -> int:
    instance, state = context.instance, context.state
    try:
        version = versions.newer(instance.tags(current.repository), current.version, state.failed)
    except (UpdateError, ValueError) as error:
        context.record(Kind.FAILURE, f"Can't look for a newer release: {error}", error=True)
        return 1
    if version is None:
        context.store.save(state)
        instance.journal(f"Jess {current.version} is the newest release to install")
        return 0
    instance.journal(f"Installing Jess {version}, from {current.version}")
    try:
        check_disk(instance.disk())
        target = instance.pull(current.repository, version)
        instance.verify(target)
        instance.stage(target)
    except UpdateError as error:
        context.record(Kind.FAILURE, f"{version} isn't installed, and Jess wasn't paused: {error}", error=True)
        return 1
    state.attempt = Attempt(current, target, timestamp(instance.now()), baseline)
    context.enter(Phase.PAUSING)
    try:
        interrupted = pause(instance)
        if interrupted:
            context.record(Kind.INFO, f"{interrupted} job(s) still running after the drain's timeout were interrupted")
        context.enter(Phase.SNAPSHOT)
        take(context)
    except UpdateError as error:
        return give_up(context, str(error))
    context.enter(Phase.SWITCHING)
    return switch(context)
