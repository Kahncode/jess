"""Results, the registry of checks and the run. A check is a function of a `Context` that returns its results."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from jess_host.doctor.facts import Context, FactTimedOutError, FactUnavailableError


class Status(StrEnum):
    PASS = "pass"  # noqa: S105 - a status, not a password
    WARNING = "warning"
    FAILURE = "failure"


@dataclass(frozen=True)
class Result:
    """
    One finding. `id` is stable across runs, so the updater can compare the results before and after an update.

    `message` says what was found; `fix`, for a warning or a failure, how to fix it.
    `stopped_by` is what kept the check from being made: it counts as a failure, but nothing was found wrong.
    """

    id: str
    status: Status
    message: str
    fix: str | None = None
    stopped_by: FactUnavailableError | None = None


@dataclass(frozen=True)
class Check:
    id: str
    group: str
    run: Callable[[Context], list[Result]]


REGISTRY: list[Check] = []


def check(
    check_id: str, *, group: str
) -> Callable[[Callable[[Context], list[Result]]], Callable[[Context], list[Result]]]:
    """Register a check of a group (`security`…). Its results' ids start with its own."""

    def register(function: Callable[[Context], list[Result]]) -> Callable[[Context], list[Result]]:
        if any(existing.id == check_id for existing in REGISTRY):
            msg = f"Two checks are named {check_id}"
            raise ValueError(msg)
        REGISTRY.append(Check(check_id, group, function))
        return function

    return register


def could_not_check(result_id: str, error: FactUnavailableError, what: str = "") -> Result:
    """The failure of a check that couldn't be made (fail closed). `what` it couldn't check, when its id doesn't say."""
    message = f"Could not check{f' {what}' if what else ''}: {error}"
    return Result(result_id, Status.FAILURE, message, "Fix what stopped the check, then run it again.", error)


def run_checks(context: Context, group: str) -> list[Result]:
    """
    Run every check of a group. One that can't read what it needs fails, saying why, and the others still run.

    One that timed out is made once more, after all the others: the machine may have been busy for a moment.
    """
    checks = [registered for registered in REGISTRY if registered.group == group]
    results = {each.id: _run(each, context) for each in checks}
    for each in checks:
        first = results[each.id]
        if any(isinstance(result.stopped_by, FactTimedOutError) for result in first):
            second = _run(each, context)
            told = {result.id for result in second}
            # What the first try found wrong stays, even if the second didn't get that far
            found = [r for r in first if r.status is Status.FAILURE and r.stopped_by is None and r.id not in told]
            results[each.id] = found + second
    return [result for each in checks for result in results[each.id]]


def _run(registered: Check, context: Context) -> list[Result]:
    try:
        return registered.run(context)
    except FactUnavailableError as error:
        return [could_not_check(registered.id, error)]


def exit_code(results: list[Result]) -> int:
    """Only failures make the command fail: warnings are reported and left to you."""
    return 1 if any(result.status is Status.FAILURE for result in results) else 0
