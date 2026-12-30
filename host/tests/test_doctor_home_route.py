"""The self-check of browsing from home: who is near the way into your tailnet, and what it reaches (tech §5.5, §1.18)."""

from dataclasses import replace

import pytest
from fake_doctor_host import ROOT, FakeHost, run, safe_host
from jess_host.doctor.answers import parse_rules
from jess_host.doctor.checks.home_route import home_route
from jess_host.doctor.core import Status
from jess_host.doctor.facts import Container, Context, FactUnavailableError, Network, PublishedPort
from jess_host.doctor.system import parse_inspect

ENV, CONFIG = ROOT / "config" / ".env", ROOT / "config" / "egress" / "config.yaml"
STATE = ROOT / "state" / "home-exit"
INSIDE, OUTSIDE = "jess_home-exit", "jess_home-exit-internet"


def with_home_route() -> FakeHost:
    host = safe_host()
    host.files[ENV] += "COMPOSE_PROFILES=home-route\n"
    [egress] = [each for each in host.running if each.name == "jess-egress-1"]
    host.running += [
        replace(
            egress,
            name="jess-egress-home-1",
            environment={"JESS_HOME_ROUTE": "yes"},
            networks=("jess_egress-secrets", INSIDE, "jess_sandbox"),
        ),
        Container(
            "jess-home-exit-1",
            {"TS_NO_LOGS_NO_SUPPORT": "true"},
            mounts=(STATE, ROOT / "config" / "home-exit" / "start.sh"),
            writable=(STATE,),
            networks=(INSIDE, OUTSIDE),
            volumes=("jess_home-exit-desk",),
        ),
    ]
    for name in ("jess_sandbox", "jess_egress-secrets"):
        there = host.networks[name]
        host.networks[name] = replace(there, containers=(*there.containers, "jess-egress-home-1"))
    host.networks[INSIDE] = Network(internal=True, containers=("jess-egress-home-1", "jess-home-exit-1"))
    host.networks[OUTSIDE] = Network(internal=False, containers=("jess-home-exit-1",))
    return host


def found(host: FakeHost) -> dict[str, tuple[Status, str]]:
    return {each.id: (each.status, each.message) for each in home_route(Context(ROOT, "jess", host))}


def test_as_shipped_the_whole_check_passes_with_it_and_without_it() -> None:
    assert found(safe_host())["home-route"] == (Status.PASS, "Browsing from home isn't set up.")
    code, results = run(with_home_route())
    assert code == 0, [each for each in results.values() if each["status"] == "failure"]
    assert results["home-route:rules"]["status"] == "pass"


def test_turned_on_without_its_containers_is_a_warning() -> None:
    host = safe_host()
    host.files[ENV] += "COMPOSE_PROFILES=home-route\n"
    assert found(host)["home-route"][0] is Status.WARNING


@pytest.mark.parametrize(
    ("service", "changes", "said"),
    [
        ("home-exit", {"networks": (INSIDE, OUTSIDE, "jess_secrets")}, "on the network jess_secrets"),
        ("home-exit", {"ports": (PublishedPort("127.0.0.1", 1055, "1055/tcp"),)}, "1055"),
        ("home-exit", {"mounts": (STATE, ROOT / "vault")}, "vault"),
        ("home-exit", {"volumes": ("jess_postgres-socket",)}, "jess_postgres-socket"),
        ("home-exit", {"environment": {"TS_AUTHKEY": "invented"}}, "TS_AUTHKEY"),
        ("egress-home", {"networks": ("jess_sandbox", INSIDE, "jess_egress-internet")}, "jess_egress-internet"),
        ("egress-home", {"ports": (PublishedPort("127.0.0.1", 8085, "8080/tcp"),)}, "8085"),
        ("egress-home", {"mounts": (CONFIG, ROOT / "data")}, "data"),
        ("egress-home", {"writable": (ROOT / "config" / "egress-keys",)}, "can write"),
        ("egress-home", {"mounts": ()}, "private"),
        ("worker", {"mounts": (ROOT / "state",)}, "jess-worker-1 mounts"),
        ("worker", {"volumes": ("jess_home-exit-desk",)}, "jess-worker-1 mounts"),
    ],
)
def test_a_container_that_is_open_or_near_its_state_fails(service: str, changes: dict[str, object], said: str) -> None:
    host = with_home_route()
    host.running = [
        replace(each, **changes) if each.name == f"jess-{service}-1" else each  # type: ignore[arg-type]
        for each in host.running
    ]
    status, message = found(host)["home-route"]
    assert status is Status.FAILURE
    assert said in message


@pytest.mark.parametrize(
    ("name", "network"),
    [
        (INSIDE, Network(internal=True, containers=("jess-egress-home-1", "jess-home-exit-1", "jess-sandbox-1"))),
        (INSIDE, Network(internal=True, containers=("jess-egress-home-1", "jess-home-exit-1", "another-1"))),
        (INSIDE, Network(internal=False, containers=("jess-egress-home-1", "jess-home-exit-1"))),
        (OUTSIDE, Network(internal=False, containers=("jess-home-exit-1", "jess-egress-home-1"))),
    ],
)
def test_nothing_else_joins_the_way_into_the_tailnet(name: str, network: Network) -> None:
    host = with_home_route()
    host.networks[name] = network
    status, message = found(host)["home-route"]
    assert status is Status.FAILURE
    assert "network" in message


def test_a_tailnet_reached_fails_and_says_where_to_narrow_the_rule_and_a_probe_with_nothing_to_try_passes() -> None:
    host = with_home_route()
    host.home = {"Jess's own address in the tailnet doesn't answer": False}
    code, results = run(host)
    told = results["home-route:rules"]
    assert (code, told["status"]) == (1, "failure")
    assert "Jess's own address in the tailnet" in told["message"]
    assert "Tailscale" in told["fix"]

    host.home = {}
    assert found(host)["home-route:rules"][0] is Status.PASS


def test_the_probe_may_try_nothing_but_not_stay_silent_and_a_named_volume_is_read_from_docker() -> None:
    assert parse_rules("{}\n", "the probe", may_be_none=True) == {}
    with pytest.raises(FactUnavailableError):
        parse_rules("", "the probe", may_be_none=True)
    with pytest.raises(FactUnavailableError):
        parse_rules("{}", "secrets")

    mounts = [{"Type": "volume", "Name": "jess_home-exit-desk"}, {"Type": "volume", "Name": "a1" * 32}]
    [container] = parse_inspect([{"Name": "/jess-home-exit-1", "Mounts": mounts}])
    assert container.volumes == ("jess_home-exit-desk",)
