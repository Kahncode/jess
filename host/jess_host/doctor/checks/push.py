"""
The key that signs your notifications (tech §3.12, §1.18): `secrets` alone can read it, and sends them nowhere else.

Its value is encrypted in `vault/`, with the master key in `config/vault-key/`: a container that mounts neither can't
have it. A copy of it anywhere else is looked for with the other credentials (`credentials`).
"""

from jess_host.doctor.checks.egress import service_of
from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context, FactUnavailableError
from jess_host.install.layout import VAULT_KEY_FOLDER

# `secrets`, and its one-shot steps
_HOLDERS = {"secrets", "secrets-key", "secrets-rotate", "secrets-fetch"}
_AS_SHIPPED = (
    "Put config/compose.yaml back as the release has it (run the installer again), then recreate the containers with "
    "`docker compose up --detach`."
)
_BUG = "Go back to the release before with `sudo jess update --rollback`, and report it: this release has a bug."


@check("push-key", group="security")
def push_key(context: Context) -> list[Result]:
    containers = {service_of(context, container): container for container in context.jess_containers()}
    if (secrets := containers.get("secrets")) is None:
        msg = "Jess's secrets container isn't there: start Jess first"
        raise FactUnavailableError(msg)
    kept = [context.root / "vault", context.root / VAULT_KEY_FOLDER]
    reached = [
        f"{container.name} mounts {path}"
        for service, container in containers.items()
        for path in container.mounts
        if service not in _HOLDERS and any(each.is_relative_to(path) or path.is_relative_to(each) for each in kept)
    ]
    if reached:
        message = (
            f"Another container than secrets reaches the vault, with your notifications' key: {'; '.join(reached)}."
        )
        return [Result("push-key", Status.FAILURE, message, _AS_SHIPPED)]
    rules = context.host.push_rules(secrets.name)
    if broken := [name for name, holds in rules.items() if not holds]:
        message = f"The rules for your notifications don't hold: {', '.join(broken)}."
        return [Result("push-key", Status.FAILURE, message, _BUG)]
    message = (
        f"Only secrets has your notifications' key, and sends them to push services alone: {len(rules)} rules tried."
    )
    return [Result("push-key", Status.PASS, message)]
