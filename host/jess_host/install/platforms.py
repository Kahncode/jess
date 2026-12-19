"""The servers Jess supports: Ubuntu LTS and Debian stable, on Intel/AMD or ARM, 64-bit (tech §1.11)."""

import re
import shlex
from dataclasses import dataclass

from jess_host.install.machine import InstallError

# `uname -m` → Debian's name for the architecture, which apt and the package repositories use
ARCHITECTURES = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}
# Ubuntu's long-term releases are the April ones of even years; 22.04 is the oldest still on standard support
_UBUNTU_LTS = re.compile(r"^(\d\d)\.04$")
_OLDEST_UBUNTU_YEAR = 22
# Debian stable, and oldstable while it still has security support
_OLDEST_DEBIAN = 12


class UnsupportedSystemError(InstallError):
    """The installer refuses this server before changing anything."""


@dataclass(frozen=True)
class Platform:
    distribution: str  # ubuntu, debian
    version: str  # 24.04, 13
    codename: str  # noble, trixie: the package repositories are named after it
    architecture: str  # amd64, arm64

    def __str__(self) -> str:
        return f"{self.distribution.capitalize()} {self.version} ({self.codename}, {self.architecture})"


def parse_os_release(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() and not key.startswith("#"):
            values[key.strip()] = " ".join(shlex.split(value)) if value.strip() else ""
    return values


def detect(kernel: str, os_release: str | None, machine: str) -> Platform:
    """The server's platform, or `UnsupportedSystemError` saying what Jess supports."""
    supported = "Jess installs on Ubuntu LTS (22.04 or later) and Debian 12 or 13, on amd64 or arm64"
    if kernel != "Linux":
        msg = f"This is {kernel}, not Linux. {supported}."
        raise UnsupportedSystemError(msg)
    architecture = ARCHITECTURES.get(machine)
    if architecture is None:
        msg = f"This server's processor is {machine}. {supported}."
        raise UnsupportedSystemError(msg)
    release = parse_os_release(os_release or "")
    distribution, version = release.get("ID", ""), release.get("VERSION_ID", "")
    codename = release.get("VERSION_CODENAME") or release.get("UBUNTU_CODENAME", "")
    if not (_supported_version(distribution, version) and codename):
        name = release.get("PRETTY_NAME") or "an unknown system (no /etc/os-release)"
        msg = f"This server runs {name}. {supported}."
        raise UnsupportedSystemError(msg)
    return Platform(distribution, version, codename, architecture)


def _supported_version(distribution: str, version: str) -> bool:
    if distribution == "ubuntu":
        match = _UBUNTU_LTS.fullmatch(version)
        return bool(match) and int(match[1]) % 2 == 0 and int(match[1]) >= _OLDEST_UBUNTU_YEAR
    if distribution == "debian":
        return version.isdigit() and int(version) >= _OLDEST_DEBIAN
    return False
