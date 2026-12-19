"""
Tailscale: signing in, and serving the app over HTTPS on the tailnet (tech §1.9).

An auth key is read from a file or typed at a hidden prompt, and reaches `tailscale up` as `file:<path>`: never as an
argument, where any user of the server could read it. The app is served on the tailnet only: never with Funnel, and
never the admin port.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from jess_host.install.actions import Run
from jess_host.install.machine import InstallError, Machine

HTTPS_PORT = 443


def sign_in_with_link() -> Run:
    return Run("Sign in to Tailscale: open the link it prints", ("tailscale", "up"), interactive=True)


def sign_in_with_key(key_file: Path) -> Run:
    return Run("Sign in to Tailscale with the auth key", ("tailscale", "up", f"--auth-key=file:{key_file}"))


@dataclass(frozen=True)
class Serve:
    """What `tailscale serve` does with the HTTPS port: nothing, Jess's app, or something else."""

    configured: bool  # it already proxies to Jess's app
    taken_by: str | None = None  # what else it serves on the port
    funnel: bool = False


def read_serve(machine: Machine) -> Serve:
    status = machine.run(["tailscale", "serve", "status", "--json"])
    if status.code != 0:
        msg = f"Can't read Tailscale's serve settings: {status.stderr.strip() or 'no answer'}"
        raise InstallError(msg)
    return parse_serve(status.stdout)


def parse_serve(text: str, app_port: int = 8080) -> Serve:
    try:
        config = json.loads(text or "{}") or {}
    except ValueError as error:
        msg = "Can't read Tailscale's serve settings"
        raise InstallError(msg) from error
    target = app_url(app_port)
    # Funnel on Jess's port would put the app on the internet; on another port, it's another program's business
    funnel = any(
        on for host_port, on in (config.get("AllowFunnel") or {}).items() if host_port.endswith(f":{HTTPS_PORT}")
    )
    for host_port, web in (config.get("Web") or {}).items():
        if not host_port.endswith(f":{HTTPS_PORT}"):
            continue
        proxies = {path: handler.get("Proxy") for path, handler in (web.get("Handlers") or {}).items()}
        if proxies == {"/": target}:
            return Serve(configured=True, funnel=funnel)
        return Serve(configured=False, taken_by=", ".join(f"{path} → {proxy}" for path, proxy in proxies.items()))
    if str(HTTPS_PORT) in (config.get("TCP") or {}):
        return Serve(configured=False, taken_by="a TCP forward", funnel=funnel)
    return Serve(configured=False, funnel=funnel)


def app_url(app_port: int) -> str:
    return f"http://127.0.0.1:{app_port}"


def serve(app_port: int) -> Run:
    """Only the app's port, from 127.0.0.1, on the tailnet: `serve`, never `funnel`."""
    return Run(
        f"Serve the app over HTTPS on the tailnet, port {HTTPS_PORT}",
        ("tailscale", "serve", "--bg", f"--https={HTTPS_PORT}", app_url(app_port)),
    )
