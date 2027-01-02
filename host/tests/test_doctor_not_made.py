"""A check that can't be made: tried again when it timed out, and told apart from one that found something wrong."""

from collections.abc import Callable

import pytest
from fake_doctor_host import run, safe_host
from jess_host.doctor.facts import ApiRoute, FactTimedOutError, FactUnavailableError


def stopping[T](answer: Callable[..., T], *errors: FactUnavailableError) -> Callable[..., T]:
    """Raise each of these errors in turn, then answer."""
    left = list(errors)

    def asked(*arguments: object) -> T:
        if left:
            raise left.pop(0)
        return answer(*arguments)

    return asked


SLOW, BROKEN = FactTimedOutError("no answer in time"), FactUnavailableError("docker failed")


@pytest.mark.parametrize(
    ("fact", "result_id"),
    [("api_routes", "api-sessions"), ("http_status", "api-sessions"), ("egress_rules", "egress:policies")],
)
@pytest.mark.parametrize(
    ("errors", "passes"), [((SLOW,), True), ((SLOW, SLOW), False), ((BROKEN,), False)], ids=["once", "twice", "broken"]
)
def test_a_check_that_timed_out_is_made_once_more_and_fails_as_not_made_if_it_cant_be(
    monkeypatch: pytest.MonkeyPatch,
    fact: str,
    result_id: str,
    errors: tuple[FactUnavailableError, ...],
    *,
    passes: bool,
) -> None:
    host = safe_host()
    monkeypatch.setattr(host, fact, stopping(getattr(host, fact), *errors))
    code, results = run(host)
    assert code == (0 if passes else 1)
    assert (results[result_id]["status"], results[result_id]["made"]) == ("pass" if passes else "failure", passes)


def test_what_is_found_wrong_is_told_even_if_the_rest_of_the_check_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    host = safe_host()
    host.routes.insert(0, ApiRoute("GET", "/api/brain", public=True))
    host.settings["seccomp"] = "no filter"
    monkeypatch.setattr(host, "http_status", stopping(host.http_status, SLOW, SLOW))
    monkeypatch.setattr(host, "sandbox_rules", stopping(host.sandbox_rules, SLOW))
    _, results = run(host)
    found = {each: result["made"] for each, result in results.items() if result["status"] == "failure"}
    assert found == {"api-sessions:GET /api/brain": True, "api-sessions": False, "sandbox": True}
