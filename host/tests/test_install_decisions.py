"""The installer's decisions from what it reads: the platforms it accepts, SSH's exposure, Tailscale's serve, .env."""

import json

import pytest
from jess_host.install.layout import render_env
from jess_host.install.machine import InstallError
from jess_host.install.platforms import UnsupportedSystemError, detect
from jess_host.install.server import Facts, Firewall, Tool, parse_ufw_status
from jess_host.install.ssh import Exposure, ssh_state
from jess_host.install.tailnet import Serve, parse_serve


@pytest.mark.parametrize(
    ("os_release", "machine", "supported"),
    [
        ('ID=ubuntu\nVERSION_ID="22.04"\nVERSION_CODENAME=jammy\n', "x86_64", True),
        ('ID=ubuntu\nVERSION_ID="26.04"\nVERSION_CODENAME=resolute\n', "aarch64", True),
        ('ID=debian\nVERSION_ID="13"\nVERSION_CODENAME=trixie\n', "aarch64", True),
        ('ID=debian\nVERSION_ID="12"\nVERSION_CODENAME=bookworm\n', "x86_64", True),
        ('ID=ubuntu\nVERSION_ID="25.04"\nVERSION_CODENAME=plucky\n', "x86_64", False),  # not LTS
        ('ID=ubuntu\nVERSION_ID="20.04"\nVERSION_CODENAME=focal\n', "x86_64", False),
        ('ID=debian\nVERSION_ID="11"\nVERSION_CODENAME=bullseye\n', "x86_64", False),
        ("ID=debian\n", "x86_64", False),  # testing and sid have no version
        ('ID=linuxmint\nVERSION_ID="22"\nVERSION_CODENAME=wilma\n', "x86_64", False),
        ('ID=debian\nVERSION_ID="13"\nVERSION_CODENAME=trixie\n', "armv7l", False),
    ],
)
def test_supported_platforms(os_release: str, machine: str, supported: bool) -> None:  # noqa: FBT001
    if supported:
        assert detect("Linux", os_release, machine).architecture in {"amd64", "arm64"}
    else:
        with pytest.raises(UnsupportedSystemError):
            detect("Linux", os_release, machine)


UFW = """\
Status: active
Logging: on (low)
Default: {default} (incoming), allow (outgoing), deny (routed)
New profiles: skip

To                         Action      From
--                         ------      ----
{rules}
"""


@pytest.mark.parametrize(
    ("default", "rules", "exposure", "opening"),
    [
        (
            "deny",
            "22/tcp                     ALLOW IN    Anywhere\n22/tcp (v6)                ALLOW IN    Anywhere (v6)",
            Exposure.OPEN,
            {"22/tcp"},
        ),
        ("deny", "OpenSSH                    LIMIT IN    Anywhere", Exposure.OPEN, {"OpenSSH"}),
        (
            "deny",
            "Anywhere on tailscale0     ALLOW IN    Anywhere\n22/tcp on tailscale0       ALLOW IN    Anywhere",
            Exposure.CLOSED,
            set(),
        ),
        ("deny", "22/tcp                     ALLOW IN    203.0.113.4", Exposure.CLOSED, set()),
        ("allow", "", Exposure.NO_FIREWALL, set()),
    ],
)
def test_ssh_exposure_through_ufw(default: str, rules: str, exposure: Exposure, opening: set[str]) -> None:
    firewall = parse_ufw_status(UFW.format(default=default, rules=rules))
    state = ssh_state(_facts(firewall, ssh_ports=(22,)))
    assert state.exposure is exposure
    assert {rule.to for rule in state.rules} == opening


def test_ssh_exposure_without_a_public_listener_or_firewall() -> None:
    assert ssh_state(_facts(Firewall(), ssh_ports=())).exposure is Exposure.CLOSED
    assert ssh_state(_facts(Firewall(), ssh_ports=(22,))).exposure is Exposure.NO_FIREWALL
    assert ssh_state(_facts(Firewall(kind="firewalld"), ssh_ports=(22,))).exposure is Exposure.UNKNOWN


JESS = {"/": {"Proxy": "http://127.0.0.1:8080"}}


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ("", Serve(configured=False)),
        ({"Web": {"h.ts.net:443": {"Handlers": JESS}}}, Serve(configured=True)),
        (
            {"Web": {"h.ts.net:443": {"Handlers": JESS}}, "AllowFunnel": {"h.ts.net:443": True}},
            Serve(configured=True, funnel=True),
        ),
        (
            {"Web": {"h.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}}},
            Serve(configured=False, taken_by="/ → http://127.0.0.1:3000"),
        ),
        ({"TCP": {"443": {"TCPForward": "127.0.0.1:9000"}}}, Serve(configured=False, taken_by="a TCP forward")),
        # Another program's site on another port, even with Funnel, is left alone
        (
            {"Web": {"h.ts.net:8443": {"Handlers": JESS}}, "AllowFunnel": {"h.ts.net:8443": True}},
            Serve(configured=False),
        ),
    ],
)
def test_tailscale_serve_settings(config: object, expected: Serve) -> None:
    assert parse_serve(config if isinstance(config, str) else json.dumps(config)) == expected


def test_unreadable_serve_settings_stop_the_installer() -> None:
    with pytest.raises(InstallError):
        parse_serve("not json")


def test_the_env_file_keeps_the_lines_it_does_not_own() -> None:
    current = "# mine\nJESS_APP_PORT=9090\nJESS_UID=1\nexport JESS_IMAGE=old\n"
    values = {"JESS_UID": "990", "JESS_IMAGE": "new", "JESS_ROOT": "/srv/jess"}
    assert (
        render_env(current, values) == "# mine\nJESS_APP_PORT=9090\nJESS_UID=990\nJESS_IMAGE=new\nJESS_ROOT=/srv/jess\n"
    )
    assert render_env(render_env(current, values), values) == render_env(current, values)


def _facts(firewall: Firewall, *, ssh_ports: tuple[int, ...]) -> Facts:
    platform = detect("Linux", 'ID=debian\nVERSION_ID="13"\nVERSION_CODENAME=trixie\n', "x86_64")
    return Facts(platform=platform, docker=Tool.WORKS, firewall=firewall, ssh_ports=ssh_ports)
