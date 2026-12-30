"""
The systemd units that run `jess home-route` once you asked in Settings: a path unit waits for `secrets`' file.

No port and no polling, as for going back to a time. The service deletes the file, so it runs once for each.
"""

from pathlib import Path

from jess_host.home_route.request import FILE
from jess_host.install.actions import Action, File, Run
from jess_host.install.host_tools import COMMAND
from jess_host.install.machine import Machine
from jess_host.update.timer import UNITS

SERVICE = "jess-home-route.service"
PATH = "jess-home-route.path"


def service_unit(root: Path) -> str:
    return f"""# Written by `jess install` and `jess update`
[Unit]
Description=Turn browsing from home on or off, as asked in Jess's settings
Wants=network-online.target
After=network-online.target docker.service

[Service]
Type=oneshot
ExecStart={COMMAND} home-route --root "{root}"
Environment=HOME=/root
SyslogIdentifier=jess-home-route
# It waits for an update under way, and an image may be downloaded
TimeoutStartSec=1h
"""


def path_unit(root: Path) -> str:
    # `%` starts a specifier, and a path is taken as it is, spaces included
    watched = str(root / FILE).replace("%", "%%")
    return f"""# Written by `jess install` and `jess update`
[Unit]
Description=Wait for browsing from home to be turned on or off in Jess's settings

[Path]
PathExists={watched}
Unit={SERVICE}

[Install]
WantedBy=multi-user.target
"""


def actions(machine: Machine, root: Path) -> list[Action]:
    """The units, enabled. Nothing when they already are."""
    wanted = {SERVICE: service_unit(root), PATH: path_unit(root)}
    written: list[Action] = [
        File(f"Write {UNITS / name}", UNITS / name, content.encode())
        for name, content in wanted.items()
        if machine.read_text(UNITS / name) != content
    ]
    if not written and machine.run(["systemctl", "is-enabled", "--quiet", PATH]).code == 0:
        return []
    return [
        *written,
        Run("Reload systemd's units", ("systemctl", "daemon-reload")),
        Run(
            f"Wait for browsing from home to be turned on or off, at every boot ({PATH})", ("systemctl", "enable", PATH)
        ),
        Run(f"Wait for it from now on ({PATH})", ("systemctl", "restart", PATH)),
    ]
