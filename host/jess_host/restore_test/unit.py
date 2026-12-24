"""The systemd timer that runs `jess restore --test` on the first of each month, after the night's update and backup."""

from pathlib import Path

from jess_host.install.actions import Action, File, Run
from jess_host.install.host_tools import COMMAND
from jess_host.install.machine import Machine
from jess_host.restore_test.flow import FAILED
from jess_host.update.timer import UNITS

SERVICE = "jess-restore-test.service"
TIMER = "jess-restore-test.timer"


def service_unit(root: Path) -> str:
    return f"""# Written by `jess install` and `jess update`
[Unit]
Description=Test that Jess's last backup in your bucket restores
Wants=network-online.target
After=network-online.target docker.service

[Service]
Type=oneshot
ExecStart={COMMAND} restore --test --root "{root}"
Environment=HOME=/root
SyslogIdentifier=jess-restore-test
# It couldn't be made now, such as during an update: again in an hour. A test that failed waits for the next month
Restart=on-failure
RestartPreventExitStatus={FAILED}
RestartSec=1h
# The download and the restore may take 3 hours each, after an update under way
TimeoutStartSec=8h
"""


TIMER_UNIT = """# Written by `jess install` and `jess update`
[Unit]
Description=Test every month that Jess's last backup in your bucket restores

[Timer]
OnCalendar=*-*-01 05:00:00
RandomizedDelaySec=1h
Persistent=true

[Install]
WantedBy=timers.target
"""


def actions(machine: Machine, root: Path) -> list[Action]:
    """The units, with the timer on. Nothing when they already are."""
    wanted = {SERVICE: service_unit(root), TIMER: TIMER_UNIT}
    written: list[Action] = [
        File(f"Write {UNITS / name}", UNITS / name, content.encode())
        for name, content in wanted.items()
        if machine.read_text(UNITS / name) != content
    ]
    if not written and machine.run(["systemctl", "is-enabled", "--quiet", TIMER]).code == 0:
        return []
    return [
        *written,
        Run("Reload systemd's units", ("systemctl", "daemon-reload")),
        Run(f"Turn on the monthly restore test ({TIMER})", ("systemctl", "enable", TIMER)),
        Run(f"Start its timer ({TIMER})", ("systemctl", "restart", TIMER)),
    ]
