"""Jess's Compose stack: its files in config/, from the image, and whether it runs."""

import json
from collections.abc import Mapping
from pathlib import Path

from jess_host.install import layout
from jess_host.install.actions import Action, File, Run
from jess_host.install.machine import Machine

SERVICES = ("postgres", "api", "worker", "secrets", "backups", "brain", "sandbox", "egress")
WAIT_SECONDS = 300
# The home route's (tech §5.5), which Compose starts with the others only while config/.env names their profile
HOME_ROUTE, PROFILES = "home-route", "COMPOSE_PROFILES"
HOME_SERVICES = ("egress-home", "home-exit")


def compose(root: Path, *args: str) -> tuple[str, ...]:
    config = root / "config"
    return ("docker", "compose", "--env-file", str(config / ".env"), "-f", str(config / "compose.yaml"), *args)


def files(machine: Machine, root: Path, deploy: Path) -> list[Action]:
    """config/compose.yaml and the files it mounts, as the image has them. Files that already match stay."""
    actions: list[Action] = []
    for relative in machine.list_files(deploy):
        content = machine.read_text(deploy / relative)
        target = root / "config" / relative
        if content is None or machine.read_text(target) == content:
            continue
        actions.append(File(f"Write {target}", target, content.encode(), 0, 0, 0o644))
    return actions


def has_home_route(env: Mapping[str, str]) -> bool:
    return HOME_ROUTE in env.get(PROFILES, "").split(",")


def running(machine: Machine, root: Path) -> bool:
    """Every long-running service is up, and healthy."""
    listed = machine.run(compose(root, "ps", "--format", "json"))
    if listed.code != 0:
        return False
    wanted = SERVICES + (HOME_SERVICES if has_home_route(layout.env_values(machine, root)) else ())
    states = {item.get("Service"): item for item in parse_ps(listed.stdout)}
    return all(
        name in states and states[name].get("State") == "running" and states[name].get("Health") in {"healthy", ""}
        for name in wanted
    )


def parse_ps(text: str) -> list[dict[str, str]]:
    """`docker compose ps --format json`: one object per line, or one list, depending on Compose's version."""
    text = text.strip()
    if not text:
        return []
    if text.startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def start(root: Path) -> Run:
    return Run(
        "Start Jess, and wait until it's healthy",
        compose(root, "up", "--detach", "--wait", "--wait-timeout", str(WAIT_SECONDS)),
    )
