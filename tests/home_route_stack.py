# ruff: noqa: T201, S108, S603 - a CI tool: it runs docker compose and prints what it found
"""
The home route on the real containers, with a stand-in for Tailscale (tests/e2e/home-route.yaml).

    python -m tests.home_route_stack docker compose --env-file <.env> -f deploy/compose.yaml -f tests/e2e/home-route.yaml

`api` gives the key and chooses the computer, as the guide does, then asks a page from the sandbox by each route: with the
computer on, with it off, and Jess's own address under an access rule that is too wide.
"""

import json
import subprocess
import sys

from tests.fake_tailscale.fake import HOME, SERVER

_KEY = "tskey-auth-tagged-invented"
_START = """
import asyncio, json, sys, uuid
from ipaddress import IPv4Address
from jess.commands.secrets.client import SecretsClient
from jess.settings import get_settings
from jess.web.home.trying import Tries
from shared.home_contract import Route

async def until(client, there):
    for _ in range(60):
        if there(said := await client.home_exit()):
            return said
        await asyncio.sleep(1)
    sys.exit(f"home-exit says {said}")

async def main():
    settings, user = get_settings(), uuid.uuid7()
    client = SecretsClient(settings.secrets)
    tries = Tries(client, settings, user)
"""
_END = """
    await client.close()

asyncio.run(main())
"""
_JOIN = f"""
    field = await client.open_home_key_field(user)
    await client.save(field.token, {_KEY.encode()!r})
    await until(client, lambda said: said.joined)
    await client.choose_home_computer(IPv4Address({HOME!r}))
    await until(client, lambda said: said.on)
"""
_ASK = f"""
    home, server = await tries.seen_address(Route.HOME), await tries.seen_address(Route.DIRECT)
    reached = await tries.tailnet_reached(IPv4Address({SERVER!r}))
    print(json.dumps([home is not None, server is not None, reached]))
"""
_TURNED_OFF = """
    await until(client, lambda said: not said.on)
"""


def main(compose: list[str]) -> int:
    def run(service: str, *command: str) -> str:
        return subprocess.run(
            [*compose, "exec", "-T", service, *command], stdout=subprocess.PIPE, text=True, check=True
        ).stdout

    def jess(*steps: str) -> str:
        return run("api", "python", "-c", "".join((_START, *steps, _END)))

    def tailnet(**changes: object) -> None:
        run("home-exit", "python", "-c", f"open('/tmp/tailnet/tailnet.json', 'w').write({json.dumps(changes)!r})")

    found = {"on": json.loads(jess(_JOIN, _ASK))}
    went_out = [json.loads(line) for line in run("home-exit", "cat", "/tmp/tailnet/forwarded").splitlines()]
    tailnet(rule="wide")
    found["a rule too wide"] = json.loads(jess(_ASK))
    tailnet(computer_on=False)
    found["off"] = json.loads(jess(_TURNED_OFF, _ASK))
    print(found, went_out)
    # By home, directly, and whether Jess's own address answered from home
    right = {"on": [True, True, False], "a rule too wide": [True, True, True], "off": [False, True, False]}
    return 0 if found == right and went_out and {each["by"] for each in went_out} == {"home"} else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
