"""What a container that must stay closed can reach and holds: shared by the checks of `brain` and `sandbox`."""

import re
from collections.abc import Collection, Mapping
from pathlib import Path

from jess_host.doctor.checks.environment import holds_secret
from jess_host.doctor.facts import Container, Context

# The app's two processes
JESS = frozenset({"api", "worker"})
FIX = (
    "Put config/compose.yaml back as the release has it (run the installer again), then recreate the "
    "container with `docker compose up --detach`."
)
# Compose names a container after its service, a one-shot's with `run` and its id
_SERVICE = re.compile(r"^(?P<service>[a-z-]+?)-(?:\d+|run-[0-9a-f]+)$")


def of_service(context: Context, *services: str) -> list[Container]:
    return [container for container in context.jess_containers() if service_of(context, container) in services]


def service_of(context: Context, container: Container) -> str:
    """As Compose names it: the project, the service, then a number, or `run` and an id for a one-shot."""
    named = _SERVICE.match(container.name.removeprefix(f"{context.project}-"))
    return named["service"] if named else container.name


def holds(container: Container, mounts: Collection[Path], read_only: Collection[Path] = ()) -> list[str]:
    """What it mounts beyond these, can write of what it only reads, or has in its environment."""
    wrong = [f"it mounts {path}" for path in container.mounts if path not in mounts]
    wrong += [f"it can write {path}" for path in container.writable if path in read_only]
    # The name alone: never the value
    return wrong + [
        f"{name} in its environment" for name, value in container.environment.items() if holds_secret(name, value, [])
    ]


def reaches(context: Context, container: Container, networks: Mapping[str, Collection[str]]) -> list[str]:
    """What is wrong with its networks: it must be on each of these, internal, with only these services beside it."""
    own = {f"{context.project}_{name}": services for name, services in networks.items()}
    wrong = [f"it is on the network {name}" for name in container.networks if name not in own]
    wrong += [f"it publishes port {port.host_port}" for port in container.ports]
    for name, services in own.items():
        if name not in container.networks:
            wrong.append(f"it isn't on the network {name}")
            continue
        network = context.host.network(name)
        if not network.internal:
            wrong.append(f"the network {name} reaches the internet")
        allowed = {each.name for each in of_service(context, *services)} | {container.name}
        wrong += [f"{other} is on the network {name}" for other in network.containers if other not in allowed]
    return wrong
