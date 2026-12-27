"""The self-check of the sandbox's way out: what no run may reach, the policies, and who is on its networks (tech §1.18)."""

from dataclasses import replace

import pytest
from fake_doctor_host import ROOT, FakeHost, safe_host
from jess_host.doctor.checks.egress import egress
from jess_host.doctor.core import Status
from jess_host.doctor.facts import Context, Network, PublishedPort

CONFIG = ROOT / "config" / "egress" / "config.yaml"


def failures(host: FakeHost) -> dict[str, str]:
    results = egress(Context(ROOT, "jess", host))
    return {result.id: result.message for result in results if result.status is Status.FAILURE}


def test_the_way_out_as_shipped_passes_and_a_server_without_it_is_told() -> None:
    assert [result.status for result in egress(Context(ROOT, "jess", safe_host()))] == [Status.PASS] * 3

    host = safe_host()
    host.running = [each for each in host.running if each.name != "jess-egress-1"]
    assert [result.status for result in egress(Context(ROOT, "jess", host))] == [Status.WARNING]


@pytest.mark.parametrize(
    ("service", "changes", "said"),
    [
        ("egress", {"networks": ("jess_sandbox", "jess_secrets")}, "jess_secrets"),
        ("egress", {"networks": ("jess_sandbox",)}, "isn't on the network jess_egress-secrets"),
        ("egress", {"ports": (PublishedPort("127.0.0.1", 8085, "8080/tcp"),)}, "8085"),
        (
            "egress",
            {"environment": {"IRON_PROXY_UPSTREAM_DENY_CIDRS": "127.0.0.0/8"}},
            "IRON_PROXY_UPSTREAM_DENY_CIDRS",
        ),
        ("egress", {"environment": {"HTTPS_PROXY": "http://elsewhere"}}, "HTTPS_PROXY"),
        ("egress", {"writable": (ROOT / "config" / "egress-keys",)}, "can write"),
        ("api", {"mounts": (ROOT / "config" / "secrets" / "egress_token",)}, "jess-api-1 mounts"),
        ("api", {"mounts": (ROOT / "config",)}, "jess-api-1 mounts"),
        ("worker", {"mounts": (ROOT / "config" / "egress-keys" / "ca.key",)}, "jess-worker-1 mounts"),
        ("worker", {"mounts": (ROOT / "config" / "run-tokens",)}, "jess-worker-1 mounts"),
    ],
)
def test_a_proxy_that_is_open_or_a_key_of_its_that_is_shared_fails(
    service: str, changes: dict[str, object], said: str
) -> None:
    host = safe_host()
    host.running = [
        replace(each, **changes) if each.name == f"jess-{service}-1" else each  # type: ignore[arg-type]
        for each in host.running
    ]
    assert said in failures(host)["egress"]


@pytest.mark.parametrize(
    ("name", "network"),
    [
        ("jess_sandbox", Network(internal=False, containers=("jess-egress-1",))),
        ("jess_sandbox", Network(internal=True, containers=("jess-egress-1", "jess-api-1"))),
        ("jess_egress-secrets", Network(internal=True, containers=("jess-egress-1", "jess-secrets-1", "other-1"))),
        ("jess_egress-internet", Network(internal=False, containers=("jess-egress-1", "jess-secrets-1"))),
    ],
)
def test_nothing_else_is_on_its_networks(name: str, network: Network) -> None:
    host = safe_host()
    host.networks[name] = network
    assert "network" in failures(host)["egress"]


@pytest.mark.parametrize(
    ("without", "kind"),
    [("10.0.0.0/8", "private"), ("100.64.0.0/10", "tailnet"), ("169.254.0.0/16", "metadata"), ("::/96", "loopback")],
)
def test_a_range_missing_from_what_no_run_may_reach_fails(without: str, kind: str) -> None:
    host = safe_host()
    host.files[CONFIG] = "".join(
        line for line in host.files[CONFIG].splitlines(keepends=True) if f'"{without}"' not in line
    )
    assert kind in failures(host)["egress:addresses"]


def test_a_list_that_is_not_there_or_a_policy_that_does_not_hold_fails() -> None:
    host = safe_host()
    host.files[CONFIG] = host.files[CONFIG].replace("upstream_deny_cidrs", "# upstream_deny_cidrs")
    host.ways_out = {"a run with Jess's tools never does": False, "a stopped run is refused": True}
    failed = failures(host)
    assert "private" in failed["egress:addresses"]
    assert "a run with Jess's tools never does" in failed["egress:policies"]
