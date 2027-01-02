"""
What a browser does for Jess (tech §5.5): one interface, whichever browser is behind it.

A step gives the page as it is then. All it says was written by the page: nothing in it is believed or obeyed.
"""

from collections.abc import Sequence
from typing import Annotated, Protocol

from pydantic import BaseModel, StringConstraints

from jess.commands.refused import CommandError

type Short = Annotated[str, StringConstraints(max_length=1_000)]


class Control(BaseModel):
    """Something on the page to act on, by its number until the next step."""

    control: int
    # `link`, `button`, `text`, `choice`, `checkbox`, `radio`, `file`, or the role the page gives it
    kind: Short
    name: Short
    value: Short = ""
    options: list[Short] = []
    needed: bool = False


class Page(BaseModel):
    address: Annotated[str, StringConstraints(max_length=10_000)]
    title: Short
    text: Annotated[str, StringConstraints(max_length=50_000)]
    controls: list[Control]
    # What it said in a window of its own since the last step
    said: list[Short] = []
    # The addresses it asked for and may not use, all along
    refused: list[Short] = []
    # The files it gave, all along: they come back once the browser is closed
    saved: list[Short] = []
    # How often it sent something to its site, all along: more than asking for a page
    sent: int = 0


class StepFailedError(CommandError):
    """The browser is still there, and nothing says the step was done."""

    code = "step_failed"


class BrowserGoneError(CommandError):
    code = "browser_gone"

    def __init__(self) -> None:
        super().__init__("The browser stopped")


class Browser(Protocol):
    """One session, with a profile of its own that goes with it. Closing it is leaving the block that opened it."""

    async def open(self, address: str) -> Page: ...

    async def read(self) -> Page: ...

    async def click(self, control: int) -> Page: ...

    async def type(self, control: int, text: str) -> Page: ...

    async def choose(self, control: int, option: str) -> Page: ...

    async def attach(self, control: int, files: Sequence[str]) -> Page: ...

    async def picture(self) -> bytes: ...

    async def close(self) -> dict[str, bytes]:
        """The files it was given by the pages."""
        ...
