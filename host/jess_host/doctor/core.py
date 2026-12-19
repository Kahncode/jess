"""Results, the registry of checks and the run. A check is a function of a `Context` that returns its results."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from jess_host.doctor.facts import Context, FactUnavailableError


class Status(StrEnum):
    PASS = "pass"  # noqa: S105 - a status, not a password
    WARNING = "warning"
    FAILURE = "failure"


@dataclass(frozen=True)
class Result:
    """
    One finding. `id` is stable across runs, so the updater can compare the results before and after an update.

    `message` says what was found; `fix`, for a warning or a failure, how to fix it.
    """

    id: str
    status: Status
    message: str
    fix: str | None = None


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


def run_checks(context: Context, group: str) -> list[Result]:
    """Run every check of a group. One that can't read what it needs fails, saying why, and the others still run."""
    results: list[Result] = []
    for registered in REGISTRY:
        if registered.group != group:
            continue
        try:
            results.extend(registered.run(context))
        except FactUnavailableError as error:
            results.append(
                Result(
                    registered.id,
                    Status.FAILURE,
                    f"Could not check: {error}",
                    "Fix what stopped the check, then run it again.",
                )
            )
    return results


def exit_code(results: list[Result]) -> int:
    """Only failures make the command fail: warnings are reported and left to you."""
    return 1 if any(result.status is Status.FAILURE for result in results) else 0
