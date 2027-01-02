"""What the Inbox shows beside the cards of Jess's work on tasks (features §9): the task, what was found and how."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from jess.commands.items.common import Owner
from jess.commands.money import Dollars


class WorkTask(BaseModel, frozen=True):
    # None: something found in a source, which is no task yet
    item_id: UUID | None
    title: str
    owner: Owner
    due: date | None
    space: str


class WorkStep(BaseModel, frozen=True):
    tool: str
    status: Literal["running", "done", "refused", "failed"]
    # In a few words, or the code of what refused it
    said: str | None


class WorkTook(BaseModel, frozen=True):
    """Behind "Show work": what its runs did, with those they started."""

    tools: list[WorkStep]
    # While it worked, without what it waited for
    seconds: float
    cost: Dollars


class OfferBeside(BaseModel, frozen=True):
    """The task an offer is for, and what Jess would do: alone, and with your yes."""

    kind: Literal["offer"] = "offer"
    task: WorkTask
    does: str
    # None: there is nothing to ask
    asks_before: str | None


class WorkBeside(BaseModel, frozen=True):
    """The task Jess's work is on, and what came of it so far."""

    kind: Literal["work"] = "work"
    task: WorkTask
    # `ready`: it is done, and a choice is left. `asks`: it waits for what only you know. `stuck`: it ended without
    state: Literal["ready", "asks", "stuck"]
    # Markdown, its last note on the task. None: it noted nothing
    found: str | None
    took: WorkTook


class SaidYes(BaseModel, frozen=True):
    """A yes of yours to work of a kind."""

    # The task it was for
    title: str
    at: datetime


class AllowBeside(BaseModel, frozen=True):
    """What Jess offers to do without asking, in which space, and after how many yeses in a row."""

    kind: Literal["allow"] = "allow"
    # After "I": "add tasks from your pictures"
    does: str
    space: str
    yeses: int
    # Of a kind of work: the last ones, the latest first. None: of something else
    answers: list[SaidYes] | None = None
