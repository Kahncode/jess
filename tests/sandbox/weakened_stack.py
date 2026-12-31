# ruff: noqa: T201, S603 - a CI tool: it runs docker compose and prints what it found
"""
The running stack with what keeps code apart weakened: the security self-check fails, and names each setting (tech §1.18).

    python -m tests.sandbox.weakened_stack <the stack's folder> docker compose --env-file <.env> -f deploy/compose.yaml

These are the settings the `sandbox` container can't see from inside, or that are the proxy's: those it refuses to start
with are in `tests.sandbox.weakened`. They are weakened together, as each is named by its own words: one the self-check
no longer sees is missing. The stack is then put back as shipped, and the self-check must pass.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
_RECREATED = ("api", "sandbox", "egress")
_LEFT_OUT = '    - "10.0.0.0/8"'
# A network of the stack, and who joins it though it may not
_JOINED = {
    "jess_sandbox": "jess-api-1",
    "jess_jess-sandbox": "jess-postgres-1",
    "jess_secrets": "jess-egress-1",
    "jess_egress-internet": "jess-secrets-1",
}

# What is weakened: the check that must fail, and what it must say of it. `{root}`: the stack's folder
NAMED = {
    "a key in the sandbox's environment": ("sandbox", "OPENROUTER_API_KEY in its environment"),
    "the sandbox on Jess's own network": ("sandbox", "it is on the network jess_app"),
    "a port of the sandbox": ("sandbox", "it publishes port 18085"),
    "a certificate the sandbox can write": ("sandbox", "it can write {root}/config/sandbox-ca"),
    "Jess on the sandbox's way out": ("sandbox", "jess-api-1 is on the network jess_sandbox"),
    "the database beside the sandbox": ("sandbox", "jess-postgres-1 is on the network jess_jess-sandbox"),
    "the sandbox's network open to the internet": ("sandbox", "the network jess_sandbox reaches the internet"),
    "a private range left out": ("egress:addresses", "private"),
    "a list that wins over the proxy's own": ("egress", "IRON_PROXY_UPSTREAM_DENY_CIDRS in jess-egress-1"),
    "a proxy of the proxy's": ("egress", "HTTPS_PROXY in jess-egress-1"),
    "a port of the proxy": ("egress", "jess-egress-1 publishes port 18086"),
    "keys the proxy can write": ("egress", "jess-egress-1 can write {root}/config/egress-keys"),
    "the proxy where the vault answers Jess": ("egress", "jess-egress-1 is on the network jess_secrets"),
    "the vault on the proxy's internet": ("egress", "jess-secrets-1 is on the network egress-internet"),
    "the authority's key shared with Jess": ("egress", "jess-api-1 mounts {root}/config/egress-keys"),
    "what signs the runs' tokens shared with Jess": ("egress", "jess-api-1 mounts {root}/config/run-tokens"),
    "the proxy's credential shared with Jess": ("egress", "jess-api-1 mounts {root}/config/secrets/egress_token"),
}


def override(root: Path, folder: Path) -> dict[str, Any]:
    """Compose puts it over deploy/compose.yaml: a mount takes the place of the one at the same path."""
    config = root / "config"
    # The self-check knows the proxy's file by its folder
    shorter = folder / "egress" / "config.yaml"
    shorter.parent.mkdir()
    shipped = (_REPO / "deploy" / "egress" / "config.yaml").read_text(encoding="utf-8").splitlines(keepends=True)
    kept = [line for line in shipped if not line.startswith(_LEFT_OUT)]
    if len(kept) != len(shipped) - 1:
        sys.exit(f"deploy/egress/config.yaml has no line {_LEFT_OUT.strip()}")
    shorter.write_text("".join(kept), encoding="utf-8")
    sandbox = {
        "environment": {"OPENROUTER_API_KEY": "invented"},
        "networks": {"app": {}},
        # Nothing listens there: that it is published is what counts
        "ports": ["127.0.0.1:18085:8085"],
        "volumes": [f"{config}/sandbox-ca:/etc/jess/ca"],
    }
    egress = {
        "environment": {"IRON_PROXY_UPSTREAM_DENY_CIDRS": "127.0.0.0/8", "HTTPS_PROXY": "http://proxy.example:8080"},
        "ports": ["127.0.0.1:18086:8080"],
        "volumes": [
            f"{config}/egress-keys:/run/jess/egress-keys",
            f"{shorter}:/etc/jess/egress/config.yaml:ro",
        ],
    }
    api = {
        "secrets": ["egress_token"],
        "volumes": [
            f"{config}/egress-keys:/run/jess/egress-keys:ro",
            f"{config}/run-tokens:/run/jess/run-tokens:ro",
        ],
    }
    return {"services": {"sandbox": sandbox, "egress": egress, "api": api}}


def _docker(*command: str) -> None:
    subprocess.run(["docker", *command], check=True, stdout=subprocess.DEVNULL)  # noqa: S607 - as the doctor finds it


def _start(compose: list[str]) -> None:
    started = ["up", "--detach", "--wait", "--wait-timeout", "120", "--force-recreate", "--no-deps", *_RECREATED]
    subprocess.run([*compose, *started], check=True)


def _open_networks() -> None:
    """The sandbox's own network made again, open to the internet, and on each network one that may not be there."""
    on_it = ("sandbox", "egress")
    for service in on_it:
        _docker("network", "disconnect", "jess_sandbox", f"jess-{service}-1")
    _docker("network", "rm", "jess_sandbox")
    _docker("network", "create", "jess_sandbox")
    for service in on_it:
        _docker("network", "connect", "--alias", service, "jess_sandbox", f"jess-{service}-1")
    for network, container in _JOINED.items():
        _docker("network", "connect", network, container)


def _as_shipped(compose: list[str]) -> None:
    """Whatever was weakened so far. Compose makes again what isn't there."""
    for network, container in _JOINED.items():
        subprocess.run(
            ["docker", "network", "disconnect", network, container],  # noqa: S607
            check=False,
            capture_output=True,
        )
    subprocess.run([*compose, "rm", "--stop", "--force", "sandbox", "egress"], check=True)
    _docker("network", "rm", "--force", "jess_sandbox")
    _start(compose)


def failures(root: Path) -> dict[str, str]:
    """What the self-check says of each check that failed."""
    doctor = [str(Path(sys.executable).with_name("jess")), "doctor", "--security", "--root", str(root), "--json"]
    said = subprocess.run(doctor, check=False, capture_output=True, text=True, timeout=600)
    found = {each["id"]: each["message"] for each in json.loads(said.stdout)["results"] if each["status"] == "failure"}
    if (said.returncode == 0) != (not found):
        sys.exit(f"exit code {said.returncode} with {len(found)} failures")
    return found


def unseen(failed: dict[str, str], root: Path) -> list[str]:
    """What was weakened and isn't named."""
    return [name for name, (check, said) in NAMED.items() if said.format(root=root) not in failed.get(check, "")]


def main(root: Path, compose: list[str]) -> int:
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "weakened.yaml"
        file.write_text(json.dumps(override(root, Path(folder))), encoding="utf-8")
        try:
            _start([*compose, "-f", str(file)])
            _open_networks()
            failed = failures(root)
        finally:
            _as_shipped(compose)
    missing = unseen(failed, root)
    for name in NAMED:
        print(f"{'BAD' if name in missing else 'ok '} {name}")
    left = failures(root)
    print(f"{'BAD' if left else 'ok '} as shipped again: {left or 'it passes'}")
    if missing:
        print(json.dumps(failed, indent=2))
    return 1 if missing or left else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve(), sys.argv[2:]))
