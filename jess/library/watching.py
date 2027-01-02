r"""
What a script that watches for something, or reads a number, takes and gives (tech §3.3), as `library/watching.py` has it for scripts.

It goes beside the library in each check, and beside each such script that runs: it is always this release's, and no
file of the library. Pydantic and the standard library alone. Jess reads the page, or asks the service: the script never
goes there, and is given what they said.

    class Given(Look): ...
    class Answer(Seen): ...

    def run(given: Given) -> Answer:
        found = re.search(r"Ski pass: ([^\n]+)", given.text)
        if found is None:
            return Answer(recognised=False)
        return Answer(recognised=True, sees=found[1], came_true=found[1] == "on sale")
"""

from typing import Annotated

from pydantic import BaseModel, Field


class Look(BaseModel):
    """What it is given. The same text always gets the same answer: there is no other input."""

    # What the page, or the service, says now
    text: str
    # What it gave as `keep` at the last look. Empty at the first
    kept: str = ""


class Seen(BaseModel):
    """What it saw."""

    # Whether the text is what it was written for. False for an error, a sign-in, or a page made again otherwise: nothing
    # else it says then counts
    recognised: bool
    # The part that matters, in the text's own words and as short as it can be: nothing that changes from day to day by
    # itself, such as a date or a counter
    sees: Annotated[str, Field(max_length=1_000)] = ""
    # Whether what is waited for has happened. None: only someone who reads `sees` can tell, and it is read when it changed
    came_true: bool | None = None
    # For a script that reads the number of a goal: that number, as the text has it now. None for any other
    number: Annotated[float, Field(ge=-1e12, le=1e12, allow_inf_nan=False)] | None = None
    # A small value to find again at the next look
    keep: Annotated[str, Field(max_length=300)] = ""
