"""
The systemd units that run `jess go-back` once you confirmed in Settings: a path unit waits for `secrets`' approval.

No port and no polling: systemd sees the file appear in `secrets`' folder. The service deletes it, whatever comes of it,
so it runs once for each. After a reboot, `jess update` finishes what was interrupted, as it does its own updates.
"""

from pathlib import Path

from jess_host.go_back.request import FILE
from jess_host.install.actions import Action, File, Run
from jess_host.install.host_tools import COMMAND
from jess_host.install.machine import Machine
from jess_host.update.timer import UNITS

SERVICE = "jess-go-back.service"
PATH = "jess-go-back.path"


def service_unit(root: Path) -> str:
    return f"""# Written by `jess install` and `jess update`
[Unit]
Description=Take Jess back to an earlier time, as confirmed in its settings
Wants=network-online.target
After=network-online.target docker.service

[Service]
Type=oneshot
ExecStart={COMMAND} go-back --root "{root}"
Environment=HOME=/root
SyslogIdentifier=jess-go-back
# It waits for an update under way, and an older moment's backups are downloaded first
TimeoutStartSec=6h
"""


def path_unit(root: Path) -> str:
    # `%` starts a specifier, and a path is taken as it is, spaces included
    watched = str(root / FILE).replace("%", "%%")
    return f"""# Written by `jess install` and `jess update`
[Unit]
Description=Wait for a time to go back to, confirmed in Jess's settings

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
        Run(f"Wait for a time to go back to, at every boot ({PATH})", ("systemctl", "enable", PATH)),
        Run(f"Wait for it from now on ({PATH})", ("systemctl", "restart", PATH)),
    ]
