"""The releases a fake registry serves, each with what it does once installed."""

from collections.abc import Iterable
from dataclasses import dataclass, field

from jess_host.update.ports import Checked

REPOSITORY = "ghcr.io/kahncode/jess"
# When it fails, it is because it couldn't be made
NOT_MADE = "sandbox"


def self_check(failing: Iterable[str]) -> dict[str, Checked]:
    """The self-check of a server as it should be, but for what fails."""
    passing = {each: Checked("pass", f"{each} is right.") for each in ("shared-folders:data", "listeners")}
    return passing | {each: Checked("failure", f"{each} is wrong.", made=each != NOT_MADE) for each in failing}


def key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


@dataclass
class Image:
    version: str
    signed: bool = True
    starts: bool = True  # `docker compose up --wait` succeeds
    ready: bool = True  # /ready: the worker ticks
    breaks_previous: bool = False  # its migration leaves a database the previous image can't start on
    doctor_failures: tuple[str, ...] = ()
    layout: dict[str, int] = field(default_factory=lambda: {"data": 0o2770})  # the folders it needs, with their modes
    parts: frozenset[str] = frozenset()  # the brain's and the sandbox's images its Compose file names
    build: int = 0  # another build of the same version: the tag now points to another image

    @property
    def digest(self) -> str:
        return "sha256:" + f"{self.build}{self.version.replace('.', '')}".rjust(64, "0")

    @property
    def notes(self) -> str:
        return f"## Features\n\n- **web:** what {self.version} brings (abc1234)\n"

    @property
    def image(self) -> str:
        return f"{REPOSITORY}@{self.digest}"
