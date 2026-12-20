"""Pause Jess through the admin API: drain, interrupt what still runs after the timeout, then read-only (§1.10)."""

from jess_host.update.ports import Instance, Pause, UpdateError

DRAIN_TIMEOUT_SECONDS = 600
# Cancelled jobs roll back and end within seconds: past this, the worker doesn't listen
INTERRUPT_TIMEOUT_SECONDS = 120
POLL_SECONDS = 5


def pause(instance: Instance) -> int:
    """Return once Jess runs no job and accepts no write. The number of jobs interrupted, or raise why it can't."""
    instance.drain()
    started = instance.now()
    interrupted = 0
    while instance.pause_status().running_jobs > 0:
        if instance.now() - started >= DRAIN_TIMEOUT_SECONDS:
            interrupted = instance.interrupt()
            _wait_interrupted(instance)
            break
        instance.sleep(POLL_SECONDS)
    instance.read_only()
    if instance.pause_status().pause is not Pause.READ_ONLY:
        msg = "Jess didn't become read-only"
        raise UpdateError(msg)
    return interrupted


def _wait_interrupted(instance: Instance) -> None:
    started = instance.now()
    while (running := instance.pause_status().running_jobs) > 0:
        if instance.now() - started >= INTERRUPT_TIMEOUT_SECONDS:
            msg = f"{running} job(s) still run {INTERRUPT_TIMEOUT_SECONDS} seconds after they were interrupted"
            raise UpdateError(msg)
        instance.sleep(POLL_SECONDS)
