"""
The brain's search reaches Jess and nothing else, holds no key, and can't change a page (tech §1.2, §1.18, §6.2).

GBrain is a large program of someone else's that reads every page: what it could do with them is closed around it.
"""

import re

from jess_host.doctor.checks.environment import holds_secret
from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Container, Context
from jess_host.install.layout import INDEX

_NETWORK = "brain"
_TOKEN = "brain_token"  # noqa: S105 - the file's name
# Compose names a container after its service, a one-shot's with `run` and its id
_SERVICE = re.compile(r"[-_](?P<service>[a-z]+)[-_](?:\d+|run-[0-9a-f]+)$")
_JESS = {"api", "worker"}


@check("brain", group="security")
def brain(context: Context) -> list[Result]:
    found = [container for container in context.jess_containers() if _service(container.name) == "brain"]
    if not found:
        message = "The brain container isn't there, so there was nothing to check. Search reads the files meanwhile."
        return [Result("brain", Status.WARNING, message, "Start it with `docker compose up --detach`.")]
    wrong = [problem for container in found for problem in (*_holds(context, container), *_reach(context, container))]
    if wrong:
        return [
            Result(
                "brain",
                Status.FAILURE,
                f"The brain container isn't closed in: {'; '.join(wrong)}.",
                "Put config/compose.yaml back as the release has it (run the installer again), then recreate the "
                "container with `docker compose up --detach`.",
            )
        ]
    message = "The brain container reaches only Jess, holds no key but the token they share, and only reads data/."
    return [Result("brain", Status.PASS, message)]


def _service(container: str) -> str | None:
    named = _SERVICE.search(container)
    return named["service"] if named else None


def _holds(context: Context, container: Container) -> list[str]:
    token = context.config / "secrets" / _TOKEN
    data, index = context.root / "data", context.root / INDEX
    wrong = [f"it mounts {path}" for path in container.mounts if path not in {token, data, index}]
    wrong += [f"it can write {path}" for path in container.writable if path == data]
    # The name alone: never the value
    return wrong + [
        f"{name} in its environment" for name, value in container.environment.items() if holds_secret(name, value, [])
    ]


def _reach(context: Context, container: Container) -> list[str]:
    own = f"{context.project}_{_NETWORK}"
    wrong = [f"it is on the network {name}" for name in container.networks if name != own]
    wrong += [f"it publishes port {port.host_port}" for port in container.ports]
    if own not in container.networks:
        return wrong if container.networks else [*wrong, "it isn't on its own network"]
    network = context.host.network(own)
    if not network.internal:
        wrong.append("its network reaches the internet")
    allowed = {each.name for each in context.jess_containers() if _service(each.name) in _JESS} | {container.name}
    return wrong + [f"{name} is on its network" for name in network.containers if name not in allowed]
