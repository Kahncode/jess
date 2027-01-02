"""
Tools, as code registers them: typed arguments a model fills in, and a function on Jess's own commands.

A tool's transactions let through only the commands it names, and those must be among what a run may do at all
(`RUN_COMMANDS`): the command layer refuses the rest, whatever the tool's code tries.
"""

from collections.abc import Awaitable, Callable, Iterable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, Executed, execute
from jess.commands.runs.leases import HeldRun
from jess.jobs import Work

if TYPE_CHECKING:
    # Its model is found through the commands
    from jess.outside.gate import Gate

# Everything a run may do by itself: your items and labels, the brain, the blocks on the Jess calendar and replans; and ask you.
# Your scheduling rules, your settings and the spending cap change only on your tap (D93): never add a command that writes
# one. Your own events change only by an effect
RUN_COMMANDS = frozenset(
    {
        "items.create",
        # A new task the user said is for this week
        "objectives.add",
        "items.change",
        "items.save_body",
        "items.complete",
        "items.drop",
        "items.bring_back",
        "items.set_aside",
        "items.wait",
        # Work on a task, which only a chat starts, with your words
        "items.work",
        # A big one's steps, and the area of one that no label fits
        "items.split",
        "items.note_area",
        # The number of a goal, and what serves it, as you say in a chat
        "measures.set",
        "measures.remove",
        "measures.add_reading",
        "items.link",
        "items.unlink",
        # What Jess knows: the commands themselves hold what a run may say, and what waits for your yes (D136)
        "brain.create_page",
        "brain.link",
        "brain.remember",
        "brain.correct",
        "brain.forget",
        # A page or a service to look at until something happens there, as you ask in a chat
        "conditions.watch",
        # What comes out of a part of a routine, on the page you gave it: the marked parts of one that has any
        "routines.keep",
        # The weekly review, then the goals review, opened and settled in a chat, as you say there
        "reviews.open",
        "reviews.correct",
        "reviews.answer",
        "reviews.keep",
        "reviews.finish",
        "reviews.skip",
        "reviews.say_how_it_went",
        "reviews.keep_quarter",
        "reviews.end_goal",
        "reviews.add_year_goal",
        # Who it is with. When a person can be reached, and what is known of them, is yours to say
        "items.set_people",
        "people.start_page",
        # How often to be in touch with someone, when you say so in a chat or a part of a routine
        "people.keep_in_touch",
        # A file of the project it is about, from the version it read: every version is kept
        "project_files.save",
        # What another agent of yours asked for in its chat, as the key's own and by its rights (tech §1.20)
        "agents.add_item",
        "agents.update_item",
        "views.keep",  # A view you asked for, once you say to keep it
        "labels.create",
        "labels.rename",
        "labels.add_to_item",
        "labels.remove_from_item",
        "blocks.move",
        "blocks.unpin",
        "plan.write",
        "plan.next_week",
        "holidays.work",  # The user works on one public holiday, as they say in a chat
        # The scripts Jess writes, once they passed their checks. From a run that read someone else's words, only a draft
        "library.keep",
        "library.keep_draft",
        # A skill, in the same way: the command refuses a run that read someone else's words
        "skills.write",
        # Questions to you: each has its own change set
        "plan.close_cards",
        "auto_reply.close_cards",
        "decisions.raise",
        "decisions.raise_approval",
        # An import that is gone through ends, as you say in its chat
        "imports.stop",
        # An effect outside Jess: the command itself decides whether it begins, or a card asks (`jess.commands.effects`)
        "effects.request",
        # What an effect did to an event of yours, which the turn's undo puts back: the write itself is the effect's
        "own_events.record",
        "own_events.record_told",
        "time_off.record",
    }
)


# The grants for the tools of the servers you connected (`services`), which are no tools of code's: to read, and to act
SERVICE_READS, SERVICE_ACTIONS = "services.read", "services.act"
# To search the web with those you picked for it: a researcher's alone
SERVICE_SEARCH = "services.search"
# What each may run, as a tool's `commands`
SERVICE_COMMANDS = {
    SERVICE_READS: frozenset[str](),
    SERVICE_ACTIONS: frozenset({"effects.request"}),
    SERVICE_SEARCH: frozenset[str](),
}


class GivenTo(StrEnum):
    """What a run is for, which says the tools it gets."""

    CHAT = "chat"
    ROUTINE = "routine"
    BACKGROUND = "background"
    # A part of your own in a routine, by itself or as a chat
    ROUTINE_PART = "routine_part"
    # The chat of the interview about how you write: only the tools that name it
    INTERVIEW = "interview"
    SUB_RUN = "sub_run"  # A run another run started
    # One that searches and reads the web: it has nothing of yours but its question
    RESEARCHER = "researcher"
    AGENT = "agent"  # A turn that answers another agent of yours, in its chat
    # One that looks at a dump and groups it: only the tools that read it
    IMPORT = "import"
    # One that reads an app you connected, by a script: only the tools of that script
    IMPORT_APP = "import_app"
    WEBSITE = "website"  # it does what you approved on a website: the browser alone


IN_INTERVIEWS = frozenset({GivenTo.INTERVIEW})
RESEARCHERS = frozenset({GivenTo.RESEARCHER})
# What it asks for is done as the key's own, never as yours
FOR_AGENTS = frozenset({GivenTo.AGENT})
IMPORTERS = frozenset({GivenTo.IMPORT})
APP_IMPORTERS = frozenset({GivenTo.IMPORT_APP})
ON_WEBSITES = frozenset({GivenTo.WEBSITE})
EVERY_RUN = frozenset(GivenTo) - IN_INTERVIEWS - RESEARCHERS - FOR_AGENTS - IMPORTERS - APP_IMPORTERS - ON_WEBSITES
# A sub-run never asks you anything: only the run that started it does (tech §1.4)
NOT_SUB_RUNS = EVERY_RUN - {GivenTo.SUB_RUN}
SUB_RUNS = RESEARCHERS | {GivenTo.SUB_RUN}
# Only you start a replan or move a block, by saying so
CHAT_ONLY = frozenset({GivenTo.CHAT})
# A part of a routine has the tools of a chat, as its words are yours (tech §3.13). Not those that change a routine
IN_ROUTINES = frozenset({GivenTo.ROUTINE_PART})
CHATS = CHAT_ONLY | IN_ROUTINES


@dataclass(frozen=True)
class Stopped:
    """A script asked you something, and stopped: the card, and where it was, as JSON, to go on from with your answer."""

    decision_id: UUID
    title: str
    state: dict[str, Any]


@dataclass(frozen=True)
class Result:
    """What a tool answers: in a few words for the record, and whole for the model."""

    said: str
    content: BaseModel
    # The card it raised for you
    decision_id: UUID | None = None
    opens: str | None = None  # The address of the app it opens for you, which only code writes: `/projects?…`
    # What the program it ran printed, for Show work: the model reads `content` alone
    output: str | None = None
    # It hasn't ended: `content` is only for the record
    stopped: Stopped | None = None


@dataclass(frozen=True)
class Call:
    """One call at work: its run, and what the tool may do."""

    held: HeldRun
    commands: frozenset[str]
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    # What words from outside go through, as the run's own calls. None: the run's by itself
    gate: Gate | None = None
    # Of a script that asked you something: where it was, with your answer
    goes_on: dict[str, Any] | None = None

    @property
    def work(self) -> Work:
        return self.held.work(self.commands)

    def transaction(self) -> AbstractAsyncContextManager[AsyncSession]:
        return self.work.transaction()

    async def execute[T](self, command: Command[T]) -> Executed[T]:
        async with self.transaction() as session:
            return await execute(session, command, actor=Actor.JESS)


# One type, or one of several
type Answers = type[BaseModel] | tuple[type[BaseModel], ...]
type ToolFunction[A: BaseModel] = Callable[[Call, A], Awaitable[Result]]


@dataclass(frozen=True)
class Tool:
    name: str
    # For the model: what it does, and when to use it
    description: str
    arguments: type[BaseModel]
    function: ToolFunction[Any]
    given_to: frozenset[GivenTo]
    commands: frozenset[str]
    # What it answers: `jess.outside.sources` declares whose words those types hold. None: all of it is someone else's
    answers: Answers | None = None
    # It waits for you: the model gets your answer, not what the function returns
    waits: bool = False
    # A model has another way to it, so it isn't told of this one
    only_in_scripts: bool = False
    # What it is given is someone's content, kept elsewhere: the record of a call says only that it was made
    unrecorded: bool = False

    def schema(self) -> dict[str, Any]:
        """What the model is told of its arguments, as JSON Schema."""
        return self.arguments.model_json_schema()


TOOLS: dict[str, Tool] = {}


def tool[A: BaseModel](  # noqa: PLR0913 - a tool's fields
    name: str,
    description: str,
    arguments: type[A],
    *,
    answers: Answers | None = None,
    given_to: frozenset[GivenTo] = EVERY_RUN,
    commands: Iterable[type[Command[Any]]] = (),
    waits: bool = False,
    only_in_scripts: bool = False,
    unrecorded: bool = False,
) -> Callable[[ToolFunction[A]], ToolFunction[A]]:
    """
    Register the function as a tool. `name` is stored with each call. `commands`: those it runs, if it writes.

    `answers`: the type of its content. A tool that doesn't say it answers with someone else's words.
    """
    may_run = frozenset(each.command for each in commands)
    if beyond := may_run - RUN_COMMANDS:
        msg = f"No tool may run {', '.join(sorted(beyond))}: raise a card instead"
        raise ValueError(msg)
    if name in TOOLS:
        msg = f"Two tools are named {name}"
        raise ValueError(msg)

    def register(function: ToolFunction[A]) -> ToolFunction[A]:
        flags = (waits, only_in_scripts, unrecorded)
        TOOLS[name] = Tool(name, description, arguments, function, given_to, may_run, answers, *flags)
        return function

    return register


def command_tool(
    command: type[Command[Any]],
    name: str,
    description: str,
    *,
    answers: Answers | None = None,
    given_to: frozenset[GivenTo] = EVERY_RUN,
) -> None:
    """A tool that is one command: its fields are the arguments. Only for a command whose every field a model may set."""

    async def run(call: Call, arguments: Command[Any]) -> Result:
        done = await call.execute(arguments)
        content = done.value if isinstance(done.value, BaseModel) else Nothing()
        return Result(done.summary or "Nothing to change", content)

    tool(name, description, command, answers=answers, given_to=given_to, commands=(command,))(run)


class Nothing(BaseModel):
    """Done, with nothing more to say."""

    done: bool = True
