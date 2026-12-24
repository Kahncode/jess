# ruff: noqa: T201 - a CI tool: it prints what the API answered
"""
For CI's `install` job: a browser with a virtual authenticator, against the installed Jess on its local port.

    python -m tests.host.passkey_client setup <code> <state.json>   # create a passkey with the installer's code
    python -m tests.host.passkey_client sign-in <state.json>        # sign in with it
    python -m tests.host.passkey_client bucket <state.json> <address>   # save the fake bucket (tests.host.fake_s3)
    python -m tests.host.passkey_client nightly <state.json>            # start the nightly backup of the files and the vault
    python -m tests.host.passkey_client copy <state.json>               # copy what changed to the bucket
    python -m tests.host.passkey_client go-back <state.json> <time>     # go back to a time, confirmed with it
    python -m tests.host.passkey_client undo <state.json>               # undo that, confirmed with it

All but `nightly` wait until it is done.

Jess's address is `--address` (the browser's origin), the API `--api`. The passkey's private key stays in the state
file, a temporary file of the job. Exit code 0 when the API signed in, 1 otherwise.
"""

import argparse
import sys
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from httpx2 import Client, HTTPError

from tests.authenticator import Authenticator
from tests.fake_bucket import BUCKET

_WITHIN_SECONDS = 600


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
    # Over HTTP, on the server itself: a browser's client would keep a Secure cookie to itself
    client.headers["Cookie"] = "; ".join(f"{cookie.name}={cookie.value}" for cookie in client.cookies.jar)


def _wait_for_backups(client: Client, is_done: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    until = time.monotonic() + _WITHIN_SECONDS
    while time.monotonic() < until:
        try:
            response = client.get("/api/backups")
            if response.is_success and is_done(backups := response.json()):
                return backups
        except HTTPError:
            pass  # Jess stops while it goes back
        time.sleep(1)
    msg = f"not done within {_WITHIN_SECONDS} seconds"
    raise TimeoutError(msg)


def save_bucket(client: Client, address: str, bucket: str) -> None:
    opened = _post(client, address, "/api/backups/bucket/fields", {})
    value = BUCKET.model_copy(update={"address": bucket}).model_dump_json().encode()
    headers = {**_headers(address), "Content-Type": "application/octet-stream"}
    client.post(opened["path"], content=value, headers=headers).raise_for_status()
    _wait_for_backups(client, lambda backups: backups["bucket"]["copied_at"] and not backups["bucket"]["copying"])


def run_now(client: Client, address: str, routine: str) -> None:
    _post(client, address, f"/api/automations/routines/{routine}/run-now", {})


def copy(client: Client, address: str) -> None:
    before = client.get("/api/backups").raise_for_status().json()["bucket"]["copied_at"]
    run_now(client, address, "backups.off_site")
    _wait_for_backups(
        client, lambda backups: backups["bucket"]["copied_at"] != before and not backups["bucket"]["copying"]
    )


def go_back(client: Client, address: str, state: Path, at: str | None) -> None:
    """To a time, or with none, undo the last one."""
    if at is None:
        undo = client.get("/api/backups").raise_for_status().json()["going_back"]["undo"]
        change = {"action": "undo", "undoes": undo["id"]}
    else:
        change = {"action": "go_back", "at": at}
    question = _post(client, address, "/api/backups/going-back", change)["value"]
    authenticator = Authenticator.from_json(state.read_text(encoding="utf-8"))
    credential = authenticator.get(question["options"], address)
    state.write_text(authenticator.to_json(), encoding="utf-8")
    _post(client, address, f"/api/backups/going-back/{question['id']}", {"credential": credential})
    done = _wait_for_backups(client, lambda backups: (backups["going_back"]["last"] or {}).get("id") == question["id"])
    last = done["going_back"]["last"]
    print(f"Going back: {last['outcome']}, {last['reason']}")
    if last["outcome"] != "done":
        raise ValueError(last["reason"])


def restore_tested(client: Client, outcome: str) -> None:
    """The last restore test had that outcome, and the Inbox has its card only when it failed."""
    last = client.get("/api/backups").raise_for_status().json()["last_test"]
    groups = client.get("/api/decisions").raise_for_status().json().values()
    cards = [card for group in groups for card in group if card["kind"] == "backups.restore_test"]
    print(f"Restore test: {last}, {len(cards)} card(s)")
    if (last or {}).get("outcome") != outcome or len(cards) != (outcome == "failed"):
        msg = f"not a restore test that {outcome}"
        raise ValueError(msg)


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
    saving = commands.add_parser("bucket")
    saving.add_argument("state", type=Path)
    saving.add_argument("bucket", help="the host and port of its S3 API")
    going_back = commands.add_parser("go-back")
    going_back.add_argument("state", type=Path)
    going_back.add_argument("at")
    tested = commands.add_parser("restore-tested")
    tested.add_argument("state", type=Path)
    tested.add_argument("outcome", choices=("passed", "failed"))
    for name in ("undo", "nightly", "copy"):
        commands.add_parser(name).add_argument("state", type=Path)
    args = parser.parse_args(argv)
    with Client(base_url=args.api, timeout=60) as client:
        try:
            if args.command == "setup":
                setup(client, args.address, args.code, args.state)
                return 0
            sign_in(client, args.address, args.state)
            if args.command == "bucket":
                save_bucket(client, args.address, args.bucket)
            elif args.command == "nightly":
                run_now(client, args.address, "backups.nightly")
            elif args.command == "copy":
                copy(client, args.address)
            elif args.command == "restore-tested":
                restore_tested(client, args.outcome)
            elif args.command in {"go-back", "undo"}:
                go_back(client, args.address, args.state, getattr(args, "at", None))
        except Exception as error:  # noqa: BLE001 - any failure is the job's failure, said once
            print(f"Refused: {error}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
