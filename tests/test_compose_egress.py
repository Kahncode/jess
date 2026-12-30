"""The sandbox's two ways out in the production Compose file (tech §1.4, §5.5), read without Docker."""

import re
import subprocess
from ipaddress import ip_address, ip_network
from pathlib import Path
from typing import Any

import pytest
import yaml

COMPOSE = Path(__file__).parents[1] / "deploy" / "compose.yaml"


@pytest.fixture(scope="module")
def services() -> dict[str, dict[str, Any]]:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def _mounts(service: dict[str, Any]) -> list[dict[str, Any]]:
    return [volume for volume in service.get("volumes", []) if isinstance(volume, dict)]


def test_the_sandbox_s_way_out_shares_its_keys_with_nobody(services: dict[str, dict[str, Any]]) -> None:
    egress = services["egress"]
    assert (egress["networks"], egress["secrets"]) == (
        ["sandbox", "egress-secrets", "egress-internet"],
        ["egress_token"],
    )
    assert (egress["cap_drop"], egress["read_only"]) == (["ALL"], True)
    assert "ports" not in egress
    # Docker shows a container's environment
    assert "environment" not in egress
    assert "@sha256:" in egress["image"]
    holders = {
        (name, mount["source"].rsplit("/", 1)[1], mount.get("read_only", False))
        for name, service in services.items()
        for mount in _mounts(service)
        if mount["source"].endswith(("/egress-keys", "/run-tokens", "/sandbox-ca"))
    }
    assert holders == {
        ("egress-keys", "egress-keys", False),
        ("egress-keys", "run-tokens", False),
        ("egress-keys", "sandbox-ca", False),
        ("egress", "egress-keys", True),
        ("egress-home", "egress-keys", True),
        ("sandbox", "sandbox-ca", True),
        ("secrets", "run-tokens", True),
    }
    assert services["egress-keys"]["network_mode"] == "none"
    on_them = {
        network: {name for name, service in services.items() if network in service.get("networks", [])}
        for network in ("sandbox", "egress-secrets", "egress-internet")
    }
    assert on_them == {
        "sandbox": {"egress", "egress-home", "sandbox"},
        "egress-secrets": {"egress", "egress-home", "secrets"},
        "egress-internet": {"egress"},
    }
    assert {name for name, service in services.items() if "egress_token" in service.get("secrets", [])} == {
        "egress",
        "egress-home",
        "secrets",
    }


def test_the_way_out_from_home_starts_only_when_asked_and_only_the_second_proxy_reaches_it(
    services: dict[str, dict[str, Any]],
) -> None:
    exit_, second, first = services["home-exit"], services["egress-home"], services["egress"]
    assert exit_["profiles"] == second["profiles"] == ["home-route"]
    assert (exit_["cap_drop"], exit_["read_only"], exit_["security_opt"]) == (["ALL"], True, first["security_opt"])
    assert not {"ports", "secrets", "cap_add", "devices", "privileged", "network_mode"} & set(exit_)
    assert "@sha256:" in exit_["image"]
    # Its state, and the folder in memory it shares with `secrets` alone: nothing else of yours
    assert [mount["source"].rsplit("}/", 1)[1] for mount in _mounts(exit_)] == ["state/home-exit"]
    assert {
        name for name, each in services.items() if "home-exit-desk:/run/jess/home-exit" in each.get("volumes", [])
    } == {
        "home-exit",
        "secrets",
    }
    # But for its networks and what turns it to them, the second proxy is the first
    apart = {"profiles", "environment", "networks", "depends_on"}
    assert {key: value for key, value in second.items() if key not in apart} == {
        key: value for key, value in first.items() if key not in apart
    }
    assert set(second["networks"]) == {"sandbox", "egress-secrets", "home-exit"}
    assert set(exit_["networks"]) == {"home-exit", "home-exit-internet"}
    for network, on_it in (("home-exit", {"egress-home", "home-exit"}), ("home-exit-internet", {"home-exit"})):
        assert {name for name, each in services.items() if network in each.get("networks", [])} == on_it
    whole = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    assert whole["networks"]["home-exit"]["internal"] is True
    assert whole["volumes"]["home-exit-desk"]["driver_opts"]["type"] == "tmpfs"


def test_the_second_proxy_takes_one_line_off_the_addresses_no_run_may_reach(
    services: dict[str, dict[str, Any]],
) -> None:
    folder = COMPOSE.parent / "egress"
    shipped = (folder / "config.yaml").read_text(encoding="utf-8")
    [edit] = re.findall(
        r"^  sed (.*?) \\\n    \"\$config\"",
        (folder / "start.sh").read_text(encoding="utf-8"),
        re.MULTILINE | re.DOTALL,
    )
    edited = subprocess.run(["/bin/sh", "-c", f"sed {edit}"], input=shipped, capture_output=True, text=True, check=True)  # noqa: S603
    first, second = (yaml.safe_load(each)["proxy"] for each in (shipped, edited.stdout))
    denied = first["upstream_deny_cidrs"]
    assert "192.0.2.0/24" in denied
    assert second["upstream_deny_cidrs"] == [each for each in denied if each != "192.0.2.0/24"]
    door = f"http://{services['home-exit']['networks']['home-exit']['ipv4_address']}:1055"
    assert second.pop("upstream_proxy") == {"http_proxy": door, "https_proxy": door}
    assert ip_address(door[7:-5]) in ip_network("192.0.2.0/24")
    assert {**second, "upstream_deny_cidrs": denied} == first


def test_a_stopped_run_s_way_out_closes_within_2_seconds() -> None:
    """The proxy uses an answer of `secrets` no longer than this. What it does then: test_egress_proxy."""
    config = yaml.safe_load((COMPOSE.parent / "egress" / "config.yaml").read_text(encoding="utf-8"))
    lasts = config["tenancy"]["config"]
    assert (lasts["fresh_for"], lasts["stale_for"]) == ("1s", "1s")
