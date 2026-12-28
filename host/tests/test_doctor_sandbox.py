"""The self-check of the sandbox: the container is closed, has its settings, and keeps its runs apart (tech §1.6, §1.18)."""

from dataclasses import replace
from pathlib import Path

import pytest
from fake_doctor_host import ROOT, FakeHost, safe_host
from jess_host.doctor.answers import parse_settings
from jess_host.doctor.checks.sandbox import sandbox
from jess_host.doctor.core import Result, Status
from jess_host.doctor.facts import Context, FactUnavailableError, Network, PublishedPort
from jess_host.install import apparmor

NAME = "jess-sandbox-1"


def checked(host: FakeHost) -> Result:
    [result] = sandbox(Context(ROOT, "jess", host))
    return result


def without_the_container(host: FakeHost) -> None:
    host.running = [each for each in host.running if each.name != NAME]


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"networks": ("jess_jess-sandbox", "jess_sandbox", "jess_app")}, "jess_app"),
        ({"networks": ("jess_sandbox",)}, "isn't on the network jess_jess-sandbox"),
        ({"mounts": (ROOT / "data",)}, "data"),
        ({"mounts": (ROOT / "config" / "secrets" / "secrets_token",)}, "secrets_token"),
        ({"writable": (ROOT / "config" / "sandbox-ca",)}, "can write"),
        ({"ports": (PublishedPort("127.0.0.1", 8085, "8085/tcp"),)}, "8085"),
        ({"environment": {"OPENROUTER_API_KEY": "invented"}}, "OPENROUTER_API_KEY"),
    ],
    ids=["another-network", "missing-network", "data", "another-secret", "writes-the-authority", "port", "key"],
)
def test_a_sandbox_that_is_open_fails(changes: dict[str, object], said: str) -> None:
    host = safe_host()
    host.running = [replace(each, **changes) if each.name == NAME else each for each in host.running]  # type: ignore[arg-type]
    result = checked(host)
    assert result.status is Status.FAILURE
    assert said in result.message


@pytest.mark.parametrize(
    ("name", "network"),
    [
        ("jess_jess-sandbox", Network(internal=True, containers=("jess-api-1", "jess-postgres-1", NAME))),
        ("jess_sandbox", Network(internal=True, containers=("jess-api-1", NAME))),
        ("jess_sandbox", Network(internal=False, containers=(NAME,))),
    ],
    ids=["postgres-beside-it", "jess-on-its-way-out", "internet"],
)
def test_its_networks_are_internal_and_join_only_who_may_talk(name: str, network: Network) -> None:
    host = safe_host()
    host.networks[name] = network
    assert checked(host).status is Status.FAILURE


def test_a_weaker_setting_or_a_rule_that_does_not_hold_fails_and_is_named() -> None:
    host = safe_host()
    host.settings["seccomp"] = "no filter"
    host.apart["a run has no network"] = False
    result = checked(host)
    assert result.status is Status.FAILURE
    assert "seccomp: no filter" in result.message
    assert "a run has no network" in result.message


@pytest.mark.parametrize("running", [True, False])
def test_the_profile_must_be_loaded_even_when_the_container_can_t_start_without_it(running: bool) -> None:  # noqa: FBT001
    host = safe_host()
    if not running:
        without_the_container(host)
    host.files |= {apparmor.ENABLED: "Y\n", apparmor.LOADED: "docker-default (enforce)\njess-sandbox (complain)\n"}
    result = checked(host)
    assert result.status is Status.FAILURE
    assert "AppArmor" in result.message

    host.files[apparmor.LOADED] += "jess-sandbox (enforce)\n"
    assert checked(host).status is (Status.PASS if running else Status.WARNING)


def test_the_list_only_root_reads_leaves_it_to_the_container_s_own_check(monkeypatch: pytest.MonkeyPatch) -> None:
    host = safe_host()
    read = host.read_text

    def read_text(path: Path) -> str | None:
        if path == apparmor.LOADED:
            msg = "Permission denied"
            raise FactUnavailableError(msg)
        return read(path)

    monkeypatch.setattr(host, "read_text", read_text)
    host.files[apparmor.ENABLED] = "Y\n"
    assert checked(host).status is Status.PASS


def test_the_container_s_answer_is_its_last_line_and_none_is_no_answer() -> None:
    assert parse_settings('a log line\n{"user": null, "seccomp": "no filter"}\n') == {
        "user": None,
        "seccomp": "no filter",
    }
    for nothing in ("", "{}", "[]", "Traceback"):
        with pytest.raises(FactUnavailableError):
            parse_settings(nothing)
