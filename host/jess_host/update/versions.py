"""Which release to install: the highest stable version above the current one, unless it already failed here."""

import re
from collections.abc import Iterable

# A stable release, as the release workflow tags it. Pre-releases (`1.2.0-rc.1`) are never installed by the updater
_STABLE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_ANY = re.compile(r"^(\d+)\.(\d+)\.(\d+)(-[0-9A-Za-z.-]+)?$")


def key(version: str) -> tuple[int, int, int, int]:
    """A sort key in SemVer order: a pre-release comes before its release. Raise ValueError for anything else."""
    match = _ANY.fullmatch(version)
    if match is None:
        msg = f"Not a release version: {version!r}"
        raise ValueError(msg)
    major, minor, patch, pre = match.groups()
    return int(major), int(minor), int(patch), 0 if pre else 1


def newer(tags: Iterable[str], current: str, failed: Iterable[str]) -> str | None:
    """
    The release to install, or None.

    Only the highest stable version counts: when it failed here before, the updater waits for a newer one rather than
    trying an older one (tech §1.10).
    """
    stable = [tag for tag in tags if _STABLE.fullmatch(tag)]
    if not stable:
        return None
    highest = max(stable, key=key)
    if key(highest) <= key(current) or highest in set(failed):
        return None
    return highest
