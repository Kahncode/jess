"""
The AppArmor profile of the `sandbox` container (tech §1.6, D169), on a server that has AppArmor.

Docker's own profile refuses the mounts that keep runs apart, and the container never runs without one. The profile
comes with these host tools, so an update's `jess layout` loads the new one before the new container starts. In
/etc/apparmor.d, AppArmor's service loads it at each boot, before Docker starts.
"""

from pathlib import Path

from jess_host.install.actions import Action, File, Run
from jess_host.install.machine import Machine

NAME = "jess-sandbox"
SOURCE = Path(__file__).with_name(f"{NAME}.apparmor")
TARGET = Path("/etc/apparmor.d") / NAME
ENABLED = Path("/sys/module/apparmor/parameters/enabled")
# Every loaded profile and its mode, a line each. Root alone reads it
LOADED = Path("/sys/kernel/security/apparmor/profiles")
_PARSER = "apparmor_parser"


def is_on(enabled: str | None) -> bool:
    """From what `ENABLED` holds; there is no such file on a server without AppArmor."""
    return (enabled or "").strip() == "Y"


def is_loaded(profiles: str) -> bool:
    return f"{NAME} (enforce)" in profiles.splitlines()


def actions(machine: Machine) -> list[Action]:
    """The profile, written and loaded. Nothing when it is, or without AppArmor."""
    if not is_on(machine.read_text(ENABLED)):
        return []
    content = SOURCE.read_text(encoding="utf-8")
    same = machine.read_text(TARGET) == content
    if same and is_loaded(machine.read_text(LOADED) or ""):
        return []
    summary = "Load the sandbox's AppArmor profile"
    if machine.which(_PARSER) is None:
        # Without it, Docker runs every container unconfined. Applied, it stops there, with this line
        summary = "Install the `apparmor` package first (`sudo apt-get install apparmor`): " + summary
    write = [] if same else [File(f"Write {TARGET}", TARGET, content.encode())]
    return [*write, Run(summary, (_PARSER, "--replace", "--write-cache", str(TARGET)))]
