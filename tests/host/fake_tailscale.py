# ruff: noqa: T201 - a stand-in for a command, it prints its answers
"""
A stand-in for the `tailscale` command, for CI's run of the installer: signed in, with the state in a JSON file.

    python fake_tailscale.py <state.json> status --json | up [...] | serve status --json | serve --bg --https=443 <url>

It signs in at once (`up`, with a login link or an auth key file), and refuses `funnel`, which Jess never uses.
"""

import json
import sys
from pathlib import Path

NAME = "jess-ci.example.ts.net"


def main(state_path: str, *args: str) -> int:
    path = Path(state_path)
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"state": "Running", "serve": {}}
    match args:
        case ("status", "--json"):
            print(
                json.dumps(
                    {"BackendState": state["state"], "Self": {"DNSName": f"{NAME}.", "TailscaleIPs": ["100.64.0.7"]}}
                )
            )
        case ("up", *_):
            state["state"] = "Running"
        case ("serve", "status", "--json"):
            print(json.dumps(state["serve"]))
        case ("serve", "--bg", https, target) if https.startswith("--https="):
            port = https.removeprefix("--https=")
            state["serve"] = {
                "TCP": {port: {"HTTPS": True}},
                "Web": {f"{NAME}:{port}": {"Handlers": {"/": {"Proxy": target}}}},
            }
        case _:
            print(f"fake tailscale: unexpected {' '.join(args)}", file=sys.stderr)
            return 1
    path.write_text(json.dumps(state), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
