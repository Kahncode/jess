# ruff: noqa: T201 - a CI tool: it prints what the API answered
"""
For CI's `install` job: a browser with a virtual authenticator, against the installed Jess on its local port.

    python -m tests.host.passkey_client setup <code> <state.json>   # create a passkey with the installer's code
    python -m tests.host.passkey_client sign-in <state.json>        # sign in with it

Jess's address is `--address` (the browser's origin), the API `--api`. The passkey's private key stays in the state
file, a temporary file of the job. Exit code 0 when the API signed in, 1 otherwise.
"""

import argparse
import sys
import uuid
from pathlib import Path
from typing import Any

from httpx2 import Client

from tests.authenticator import Authenticator


def _headers(address: str) -> dict[str, str]:
    return {"Origin": address, "X-Jess-CSRF": "1", "Idempotency-Key": str(uuid.uuid4())}


def _post(client: Client, address: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(path, json=body, headers=_headers(address))
    print(f"POST {path}: {response.status_code}")
    response.raise_for_status()
    return response.json()


def setup(client: Client, address: str, code: str, state: Path) -> None:
    authenticator = Authenticator()
    ceremony = _post(client, address, "/api/setup/options", {})
    credential = authenticator.create(ceremony["options"], address)
    _post(
        client,
        address,
        "/api/setup",
        {"challenge_id": ceremony["challenge_id"], "setup_code": code, "credential": credential},
    )
    state.write_text(authenticator.to_json(), encoding="utf-8")


def sign_in(client: Client, address: str, state: Path) -> None:
    authenticator = Authenticator.from_json(state.read_text(encoding="utf-8"))
    ceremony = _post(client, address, "/api/sign-in/options", {})
    credential = authenticator.get(ceremony["options"], address)
    _post(client, address, "/api/sign-in", {"challenge_id": ceremony["challenge_id"], "credential": credential})
    state.write_text(authenticator.to_json(), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", default="http://127.0.0.1:8080")
    parser.add_argument("--address", required=True, help="Jess's address, the browser's origin")
    commands = parser.add_subparsers(dest="command", required=True)
    set_up = commands.add_parser("setup")
    set_up.add_argument("code")
    set_up.add_argument("state", type=Path)
    signing_in = commands.add_parser("sign-in")
    signing_in.add_argument("state", type=Path)
    args = parser.parse_args(argv)
    with Client(base_url=args.api) as client:
        try:
            if args.command == "setup":
                setup(client, args.address, args.code, args.state)
            else:
                sign_in(client, args.address, args.state)
        except Exception as error:  # noqa: BLE001 - any failure is the job's failure, said once
            print(f"Refused: {error}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
