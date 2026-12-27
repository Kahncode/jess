"""The self-check of the brain container: closed around a large program of someone else's (tech §1.18, §6.2)."""

import json
from dataclasses import replace

import pytest
from fake_doctor_host import ROOT, FakeHost, safe_host
from jess_host.doctor.checks.brain import brain
from jess_host.doctor.core import Result, Status
from jess_host.doctor.facts import Container, Context, FactUnavailableError, Network, PublishedPort
from jess_host.doctor.system import parse_inspect, parse_network


def checked(host: FakeHost) -> Result:
    [result] = brain(Context(ROOT, "jess", host))
    return result


def changed(**changes: object) -> FakeHost:
    host = safe_host()
    host.running = [
        replace(each, **changes) if each.name == "jess-brain-1" else each  # type: ignore[arg-type]
        for each in host.running
    ]
    return host


def test_the_shipped_brain_container_passes() -> None:
    assert checked(safe_host()).status is Status.PASS


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"networks": ("jess_app", "jess_brain")}, "jess_app"),
        ({"networks": ("bridge",)}, "bridge"),
        ({"networks": ()}, "isn't on the network jess_brain"),
        ({"ports": (PublishedPort("127.0.0.1", 8084, "8084/tcp"),)}, "8084"),
        ({"mounts": (ROOT / "config" / "secrets" / "secrets_token",)}, "secrets_token"),
        ({"mounts": (ROOT / "vault",)}, "vault"),
        ({"writable": (ROOT / "data", ROOT / "index")}, "can write"),
        ({"environment": {"OPENROUTER_API_KEY": "invented"}}, "OPENROUTER_API_KEY"),
    ],
    ids=["another-network", "only-another", "none", "port", "another-secret", "vault", "writes-data", "key"],
)
def test_a_brain_container_that_is_open_fails(changes: dict[str, object], said: str) -> None:
    result = checked(changed(**changes))
    assert result.status is Status.FAILURE
    assert said in result.message


@pytest.mark.parametrize(
    "network",
    [
        Network(internal=False, containers=("jess-api-1", "jess-brain-1")),
        Network(internal=True, containers=("jess-api-1", "jess-brain-1", "other-1")),
    ],
    ids=["reaches-the-internet", "shared-with-another"],
)
def test_the_brain_s_network_is_internal_and_jess_s_alone(network: Network) -> None:
    host = safe_host()
    host.networks["jess_brain"] = network
    assert checked(host).status is Status.FAILURE


def test_without_its_container_it_warns() -> None:
    host = safe_host()
    host.running = [each for each in host.running if each.name != "jess-brain-1"]
    assert checked(host).status is Status.WARNING


def test_networks_and_writable_folders_are_read_from_docker() -> None:
    mounts = [
        {"Type": "bind", "Source": "/srv/jess/data", "RW": False},
        {"Type": "bind", "Source": "/srv/jess/index", "RW": True},
        {"Type": "volume", "Source": "/var/lib/docker/volumes/x", "RW": True},
    ]
    inspected = [{"Name": "/jess-brain-1", "Mounts": mounts, "NetworkSettings": {"Networks": {"jess_brain": {}}}}]
    [container] = parse_inspect(json.loads(json.dumps(inspected)))
    assert isinstance(container, Container)
    assert [path.name for path in container.mounts] == ["data", "index"]
    assert [path.name for path in container.writable] == ["index"]
    assert container.networks == ("jess_brain",)

    network = parse_network([{"Internal": True, "Containers": {"b": {"Name": "jess-brain-1"}, "a": {"Name": "a"}}}])
    assert network == Network(internal=True, containers=("a", "jess-brain-1"))
    with pytest.raises(FactUnavailableError):
        parse_network([])
