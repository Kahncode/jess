"""
What counts as healthy (tech §1.10).

The API answers as the expected release, the worker ticked since it started, and the security self-check has no
failure it didn't have before the update.
"""

from collections.abc import Collection, Mapping

from jess_host.update.ports import Checked, Health, Instance, UpdateError

TIMEOUT_SECONDS = 300
POLL_SECONDS = 5
FAILURE = "failure"
# What a sign-in at Google may do, and what your access rule in Tailscale lets through, seen only while your computer is
# awake. No release changes them: going back would mend nothing
_NOT_OF_A_RELEASE = frozenset({"mail-sending", "home-route:rules"})


def problem(health: Health, version: str, elapsed: float) -> str | None:
    """Why the running release isn't healthy yet, or None."""
    if health.version is None:
        return "the API doesn't answer"
    if health.version != version:
        return f"the API runs {health.version}, not {version}"
    if not health.ready or health.seconds_since_tick is None:
        return "Jess isn't ready: the database doesn't answer, or the worker doesn't tick"
    if health.seconds_since_tick > elapsed:
        return "the worker hasn't ticked since the release started"
    return None


def wait_healthy(instance: Instance, version: str, started: float) -> None:
    """Return once the release `version`, started at `started`, is healthy; raise why it isn't at the timeout."""
    while True:
        now = instance.now()
        reason = problem(instance.health(), version, now - started)
        if reason is None:
            return
        if now - started >= TIMEOUT_SECONDS:
            msg = f"{version} isn't healthy after {TIMEOUT_SECONDS} seconds: {reason}"
            raise UpdateError(msg)
        instance.sleep(POLL_SECONDS)


def failures(results: Mapping[str, Checked]) -> list[str]:
    return sorted(result_id for result_id, result in results.items() if result.status == FAILURE)


def new_failures(baseline: Collection[str], results: Mapping[str, Checked]) -> list[str]:
    """Failures of checks that didn't fail before the update: only those count against the release."""
    return [each for each in failures(results) if each not in baseline and each not in _NOT_OF_A_RELEASE]


def check_release(instance: Instance, version: str, started: float, baseline: Collection[str]) -> None:
    """Return once the new release is healthy, with no new self-check failure; raise why it isn't."""
    wait_healthy(instance, version, started)
    new = new_failures(baseline, instance.doctor(version))
    if new:
        msg = f"the security self-check has new failures: {', '.join(new)}"
        raise UpdateError(msg)
