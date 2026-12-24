"""
From the snapshot on: start the new release and check it, then finish, or roll back to the snapshot (D40).

Each function is safe to run again from the start: after an interruption, the next start calls the one of the phase
the state file names.
"""

from jess_host.update import health
from jess_host.update.cleanup import cleanup
from jess_host.update.context import Context
from jess_host.update.ports import UpdateError
from jess_host.update.snapshot import CONFIG, DATABASE, VAULT, complete
from jess_host.update.state import Kind, Phase


def repair(context: Context) -> None:
    """The folders as the layout of the release in place wants them. What can't be repaired is recorded."""
    instance = context.instance
    try:
        if context.state.phase in {Phase.SWITCHING, Phase.FINISHING}:
            # The new release is in place, and these host tools may still be the previous one's
            fixed = instance.apply_layout(context.attempt.target.version)
        else:
            fixed = instance.repair_folders()
    except UpdateError as error:
        context.record(Kind.FAILURE, f"Can't check the folders' owners and modes: {error}", error=True)
        return
    for line in fixed:
        context.record(Kind.REPAIR, f"Repaired: {line}", error=True)


def switch(context: Context) -> int:
    """Install the release, start it and check it. The pause stays until it is healthy (D40)."""
    attempt, instance = context.attempt, context.instance
    try:
        # After the snapshot, which a rollback restores, and before the Compose file that mounts what it creates
        for line in instance.apply_layout(attempt.target.version):
            context.record(Kind.INFO, f"For {attempt.target.version}: {line}")
        started = instance.now()
        instance.install_release(attempt.target)
        instance.journal(f"Starting Jess {attempt.target.version} and checking it's healthy, which can take minutes")
        instance.start()
        health.check_release(instance, attempt.target.version, started, attempt.baseline)
    except UpdateError as error:
        attempt.reason = f"{attempt.target.version} is unhealthy: {error}"
        context.enter(Phase.ROLLING_BACK)
        context.record(Kind.FAILURE, f"Rolling back: {attempt.reason}", error=True)
        return rollback(context)
    context.enter(Phase.FINISHING)
    return finish(context)


def finish(context: Context) -> int:
    attempt, instance, state = context.attempt, context.instance, context.state
    try:
        instance.link_tools(attempt.target.version)
        instance.resume()
    except UpdateError as error:
        # Healthy, but still paused: the next start tries again
        context.record(Kind.FAILURE, f"{attempt.target.version} is healthy, but the pause stays: {error}", error=True)
        return 1
    state.previous, state.current = attempt.previous, attempt.target
    context.outcome("updated")
    message = f"Updated from {attempt.previous.version} to {attempt.target.version}, and lifted the pause"
    state.attempt = None
    state.phase = Phase.IDLE
    context.record(Kind.UPDATE, message)
    cleanup(context)
    return 0


def rollback(context: Context) -> int:
    """The previous image, Compose file and host tools, and always the snapshot (D40); then the pause is lifted."""
    attempt, instance, state = context.attempt, context.instance, context.state
    if attempt.target.version not in state.failed:
        state.failed.append(attempt.target.version)  # never tried again: the updater waits for a newer one
    try:
        folder = complete(context.snapshot_folder())
        instance.stop()
        instance.restore_config(folder / CONFIG)
        repair(context)  # the new release's layout may have changed a folder outside config/
        instance.restore_vault(folder / VAULT)
        instance.start_database()
        instance.restore_database(folder / DATABASE)
        started = instance.now()
        instance.start()
        health.wait_healthy(instance, attempt.previous.version, started)
        instance.link_tools(attempt.previous.version)
        instance.resume()
    except UpdateError as error:
        return _rollback_failed(context, str(error))
    context.outcome("rolled_back", attempt.reason)
    message = (
        f"Rolled back to {attempt.previous.version} with the snapshot {attempt.snapshot}, and lifted the pause. "
        f"{attempt.target.version} won't be tried again. Why: {attempt.reason}"
    )
    state.attempt, state.phase, state.recovery = None, Phase.IDLE, []
    context.record(Kind.ROLLBACK, message, error=True)
    return 1


def _rollback_failed(context: Context, reason: str) -> int:
    """Leave Jess stopped and keep the snapshot: a person recovers it (`jess status` says how)."""
    attempt, instance, state = context.attempt, context.instance, context.state
    try:
        instance.stop()
    except UpdateError as error:
        reason = f"{reason}; stopping Jess failed too: {error}"
    context.outcome("rollback_failed", f"{attempt.reason}; the rollback failed: {reason}")
    state.recovery = recovery_steps(context)
    context.enter(Phase.ROLLBACK_FAILED)
    context.record(
        Kind.FAILURE,
        f"The rollback to {attempt.previous.version} failed: {reason}. Jess is stopped and the snapshot "
        f"{attempt.snapshot} is kept: `sudo jess status` says how to recover",
        error=True,
    )
    return 1


def recovery_steps(context: Context) -> list[str]:
    attempt, config = context.attempt, context.instance.root / "config"
    folder = context.snapshot_folder()
    return [
        (
            "Read why: `sudo journalctl -u jess-update.service`, and the containers' logs with `sudo docker compose "
            f"--env-file {config / '.env'} -f {config / 'compose.yaml'} logs`."
        ),
        (
            "Fix the cause, then run `sudo jess update --rollback`: it restores the snapshot again, starts "
            f"{attempt.previous.version} and lifts the pause once it is healthy."
        ),
        (
            f"By hand instead: the snapshot is {folder}. `{CONFIG}/` goes back over config/, whose "
            f"vault-key/ you keep: the snapshot has no copy of the vault's master key. `{VAULT}/` holds the vault's file, "
            f"which goes back into vault/, the jess user's alone. `{DATABASE}` is a "
            "`pg_dump --format custom` of the jess database, and manifest.json names the image "
            f"({attempt.previous.image})."
        ),
    ]


def give_up(context: Context, reason: str) -> int:
    """Before the switch: delete the partial snapshot and lift the pause. Nothing else changed."""
    attempt, instance, state = context.attempt, context.instance, context.state
    try:
        if attempt.snapshot is not None:
            instance.remove_snapshot(attempt.snapshot)
        instance.resume()
    except UpdateError as error:
        # The phase stays, so the next start lifts the pause
        context.record(Kind.FAILURE, f"The update to {attempt.target.version} stopped ({reason}), and lifting the "
                       f"pause failed: {error}", error=True)  # fmt: skip
        return 1
    context.outcome("stopped", reason)
    state.attempt, state.phase = None, Phase.IDLE
    context.record(
        Kind.FAILURE, f"The update to {attempt.target.version} stopped before anything changed: {reason}. Jess resumed"
    )
    return 1
