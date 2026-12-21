"""
The systemd service that runs `jess update --scheduled`, and its timer: the update window.

In the window, a newer release installs as Jess's update mode allows: by itself, or after a yes on its card. Nightly
by default, or every few minutes with `JESS_UPDATE_EVERY` in config/.env (`nightly`, `30m`, `2h`; at least 5
minutes). The service also runs at every boot, so an update a reboot interrupted is finished or rolled back (tech
§1.10).
"""

import re
from pathlib import Path

from jess_host.install.actions import Action, File, Run
from jess_host.install.host_tools import COMMAND
from jess_host.install.machine import InstallError, Machine

UNITS = Path("/etc/systemd/system")
SERVICE = "jess-update.service"
TIMER = "jess-update.timer"
SETTING = "JESS_UPDATE_EVERY"
NIGHTLY = "nightly"
MINIMUM_MINUTES = 5
_EVERY = re.compile(r"^(\d+)\s*([mh])$")


def minutes(value: str | None) -> int | None:
    """None for nightly, the default; minutes otherwise. Raise InstallError for anything else."""
    text = (value or NIGHTLY).strip().lower()
    if text == NIGHTLY:
        return None
    match = _EVERY.fullmatch(text)
    count = int(match.group(1)) * (60 if match.group(2) == "h" else 1) if match else 0
    if count < MINIMUM_MINUTES:
        msg = f"{SETTING}={value!r} in config/.env: write `{NIGHTLY}`, or a period of {MINIMUM_MINUTES}m or more"
        raise InstallError(msg)
    return count


def service_unit(root: Path) -> str:
    return f"""# Written by `jess install` and `jess update`
[Unit]
Description=Jess's updater: recovers an interrupted update, repairs the folders, runs the self-check, installs a newer release as Jess's update mode allows
Wants=network-online.target
After=network-online.target docker.service

[Service]
Type=oneshot
ExecStart={COMMAND} update --scheduled --root "{root}"
# Docker, cosign and uv keep their configuration and caches in root's home, which systemd doesn't set
Environment=HOME=/root
SyslogIdentifier=jess-update
# The drain alone may take 10 minutes, then the snapshot, the start and the health check
TimeoutStartSec=3h

[Install]
# At every boot too: an update a reboot interrupted is finished or rolled back
WantedBy=multi-user.target
"""  # noqa: S608 - a systemd unit, not SQL


def timer_unit(every: int | None) -> str:
    if every is None:
        schedule = "OnCalendar=*-*-* 03:00:00\nRandomizedDelaySec=1h\nPersistent=true"
        description = "nightly"
    else:
        schedule = f"OnActiveSec={every}min\nOnUnitInactiveSec={every}min"
        description = f"every {every} minutes"
    return f"""# Written by `jess install` and `jess update`, from {SETTING} in config/.env
[Unit]
Description=Run Jess's updater {description}

[Timer]
{schedule}

[Install]
WantedBy=timers.target
"""


def actions(machine: Machine, root: Path, every: str | None) -> list[Action]:
    """The units as the setting wants them, enabled. Nothing when they already are."""
    wanted = {SERVICE: service_unit(root), TIMER: timer_unit(minutes(every))}
    written: list[Action] = [
        File(f"Write {UNITS / name}", UNITS / name, content.encode())
        for name, content in wanted.items()
        if machine.read_text(UNITS / name) != content
    ]
    enabled = machine.run(["systemctl", "is-enabled", "--quiet", TIMER]).code == 0
    if not written and enabled:
        return []
    return [
        *written,
        Run("Reload systemd's units", ("systemctl", "daemon-reload")),
        Run(f"Run the updater at every boot ({SERVICE})", ("systemctl", "enable", SERVICE)),
        Run(f"Turn on the updater's timer ({TIMER})", ("systemctl", "enable", TIMER)),
        Run(f"Start the updater's timer with its schedule ({TIMER})", ("systemctl", "restart", TIMER)),
    ]
