"""
The run that looks for work to offer (tech §1.3, §4.1 Structured): one typed answer of the cheap model, with no tools.

It says what Jess would do and which kind of work it is. Whether that is offered, begun or left is code's (`offering`).
"""

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.agreement.texts import how_to_work
from jess.commands.brain.core import core_facts
from jess.commands.captures.placing import Placing
from jess.commands.captures.reading import Reading
from jess.commands.captures.views import get_capture
from jess.commands.costs.ledger import Purpose
from jess.commands.injection.origins import outside_items
from jess.commands.items.common import get_item
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.learning.lengths import nearest_project
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.settings import read_settings
from jess.commands.slow_burn.finding import is_never_got_to
from jess.commands.wording import key_of
from jess.commands.work_offers.kinds import NamedKind, told_kinds
from jess.commands.work_offers.looking import look_failed
from jess.commands.work_offers.offering import Asks, Does, Offered, OfferWork, is_unanswered
from jess.commands.work_offers.states import words_of_item
from jess.db.capture_models import CaptureThing
from jess.db.fencing import RunStoppedError
from jess.db.item_models import Item
from jess.db.pause import JessIsUpdatingError
from jess.db.source_models import SourceSegment
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.db.work_offer_models import WorkKind, WorkLook, WorkOffer
from jess.settings import get_settings

if TYPE_CHECKING:
    from pydantic_ai.models import Model

    from jess.tools.loaded import Loaded

# What is read of a task's notes: the start says what it is about
_NOTES_READ = 8_000


class WorkSeen(BaseModel):
    """`kind`: the short name of one there is, such as `K2`. `new_kind`: none of them fits."""

    model_config = ConfigDict(extra="forbid")
    does: Does
    asks_before: Asks | None = None
    kind: str | None = None
    new_kind: NamedKind | None = None


class Looked(BaseModel):
    """`offer` is null when there is nothing worth offering."""

    model_config = ConfigDict(extra="forbid")
    offer: WorkSeen | None


@dataclass(frozen=True)
class Seen:
    """What the model is told of, as the benchmark gives it too."""

    title: str
    notes: str = ""
    project: str | None = None
    # What Jess did for it already
    done: tuple[str, ...] = ()
    # Nothing happened to it for weeks
    never_got_to: bool = False
    # By the short names the model gives back: the kind's name and what belongs to it
    kinds: tuple[tuple[str, str, str | None], ...] = ()
    language: str | None = None

    @property
    def told(self) -> str:
        kinds = [f"- {ref}: {name}{f'. {belongs}' if belongs else ''}" for ref, name, belongs in self.kinds]
        parts = [
            f"The task: {self.title}",
            f"Its notes:\n{self.notes}" if self.notes.strip() else "",
            f"It is part of: {self.project}" if self.project else "",
            "The user never gets to it: nothing happened to it for weeks." if self.never_got_to else "",
            "You did this for it already:\n" + "\n".join(f"- {each}" for each in self.done) if self.done else "",
            "The kinds of work there are:\n" + "\n".join(kinds) if kinds else "There are no kinds of work yet.",
            f"The user's language: {self.language}." if self.language else "",
        ]
        return "\n\n".join(each for each in parts if each)


@dataclass(frozen=True)
class _About:
    user: UUID
    look: WorkLook
    space_id: UUID
    project_id: UUID | None
    seen: Seen
    kinds: dict[str, WorkKind]
    # Its words may be someone else's
    outside: bool
    assistant: str
    working: str


@agent_job(name="work.look_run")
async def look_for_offer(held: HeldRun) -> Outcome:
    look_id = UUID((held.state or {})["look"])
    try:
        return await _look(held, look_id)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except Exception as error:
        async with held.record.transaction() as session:
            await look_failed(session, look_id, held.id)
        if isinstance(error, CommandError):
            return Outcome(result=RunResult.FAILED, output=str(error))
        raise


async def _look(held: HeldRun, look_id: UUID) -> Outcome:
    async with held.record.transaction() as session:
        about = await _read(session, held, look_id)
    if about is None:
        return Outcome(result=RunResult.SILENT, output="It changed meanwhile")
    seen = await _checked(held, about) if about.outside else about.seen
    offer = None if seen is None else await _asked(held, about, seen)
    look = about.look
    command = OfferWork(
        item_id=look.item_id,
        thing_id=look.thing_id,
        space_id=about.space_id,
        words=look.words,
        offer=offer,
        outside=about.outside,
    )
    async with held.work(frozenset({OfferWork.command})).transaction() as session:
        # Nothing to write, unless what was offered in its former words is over
        if offer is None and look.thing_id is None and not await is_unanswered(session, look.item_id):
            return Outcome(result=RunResult.SILENT, output="Nothing to offer")
        done = await execute(session, command, actor=Actor.JESS)
    return Outcome(result=RunResult.DELIVER, output=done.summary or "")


async def _read(session: AsyncSession, held: HeldRun, look_id: UUID) -> _About | None:
    from jess.tools.loaded import CORE_LOADED, Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    look = await session.scalar(select(WorkLook).where(WorkLook.id == look_id, WorkLook.run_id == held.id))
    if look is None:
        return None
    core = await core_facts(session)
    loaded = Loaded(pages=dict(CORE_LOADED) if core else {})
    if look.item_id is not None:
        space_id, project_id, seen = await _of_item(session, look.item_id, quiet=look.never_at is not None)
        same = select(Item.id).where(Item.id == look.item_id, words_of_item() == look.words)
        if await session.scalar(same) is None:
            return None
        outside = bool(await outside_items(session, (), {look.item_id}))
        loaded.items, loaded.whole = {look.item_id}, {look.item_id}
    else:
        assert look.thing_id is not None  # noqa: S101 - a constraint
        space_id, seen = await _of_found(session, look.thing_id, loaded)
        project_id, outside = None, True
    loaded.untrusted = outside
    await record_sources(session, held.id, loaded)
    kinds = {f"K{at}": each for at, each in enumerate(await told_kinds(session, space_id), start=1)}
    told = tuple((ref, each.name, each.belongs) for ref, each in kinds.items())
    seen = replace(seen, kinds=told, language=(await read_settings(session)).locale)
    working = "\n\n".join(each for each in (await how_to_work(session, space_id), core) if each)
    name = await assistant_name(session, get_settings().data.root)
    user_id = await require_user(session)
    return _About(user_id, look, space_id, project_id, seen, kinds, outside, name, working)


async def _of_item(session: AsyncSession, item_id: UUID, *, quiet: bool) -> tuple[UUID, UUID | None, Seen]:
    item = await get_item(session, item_id)
    project_id = await nearest_project(session, item.parent_id)
    project = None if project_id is None else await get_item(session, project_id)
    if project is not None and await outside_items(session, {project.id}):
        project = None  # someone else's words would come beside yours
    # What someone else's words made it do is left out: code offers no kind twice on a task anyway
    done = select(WorkOffer.does).join(Run, Run.id == WorkOffer.run_id).where(WorkOffer.item_id == item.id)
    done = done.where(WorkOffer.state.in_(("accepted", "began")), ~Run.tainted).order_by(WorkOffer.id)
    before = tuple((await session.scalars(done)).all())
    title = None if project is None else project.title
    never = quiet and await is_never_got_to(session, item.id)
    return item.space_id, project_id, Seen(item.title, item.body[:_NOTES_READ], title, before, never)


async def _of_found(session: AsyncSession, thing_id: UUID, loaded: Loaded) -> tuple[UUID, Seen]:
    thing = (await session.scalars(select(CaptureThing).where(CaptureThing.id == thing_id))).one()
    reading, capture = Reading.model_validate(thing.reading), await get_capture(session, thing.capture_id)
    if reading.source is not None:
        segment = reading.source.segment_id
        of = select(SourceSegment.source_id).where(SourceSegment.id == segment)
        if (source_id := await session.scalar(of)) is not None:
            loaded.sources[source_id] = {segment}
    said = reading.said if key_of(reading.said) != key_of(reading.title) else ""
    notes = "\n\n".join(each for each in (reading.notes, said) if each.strip())
    return await Placing(session, capture).space_of(reading), Seen(reading.title, notes[:_NOTES_READ])


async def _checked(held: HeldRun, about: _About) -> Seen | None:
    """Someone else's words, marked. None: they weren't checked, or seem to give orders, so nothing is offered."""
    from jess.commands.decisions.beside import FoundIn  # noqa: PLC0415 - as below
    from jess.commands.injection.checked import Verdict  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415 - it uses models, which use the commands

    gate, seen, look = Gate(held), about.seen, about.look
    of_item = look.item_id is not None
    thing = FoundIn(place="item" if of_item else "capture", id=look.item_id or look.thing_id, name=seen.title)
    verdict = (await gate.verdicts({thing: [each for each in (seen.title, seen.notes) if each.strip()]}))[thing]
    if verdict is Verdict.HELD:
        return None
    if verdict is Verdict.UNCHECKED:
        raise NotCheckedError
    return replace(
        seen, title=gate.say(seen.title, verdict), notes=gate.say(seen.notes, verdict) if seen.notes.strip() else ""
    )


class NotCheckedError(CommandError):
    code = "not_checked"

    def __init__(self) -> None:
        super().__init__("I couldn't check the words that came from outside")


def problem_of(answer: Looked, refs: frozenset[str], outside: str | None) -> str | None:
    """What is wrong with it, for the model. `outside`: someone else's words, whose own words name no kind."""
    if (offer := answer.offer) is None:
        return None
    if (offer.kind is None) == (offer.new_kind is None):
        return "Give `kind` or `new_kind`, not both"
    if offer.kind is not None and offer.kind not in refs:
        return "`kind` is the short name of a kind you were given, such as K1"
    if outside is None or offer.new_kind is None:
        return None
    if f" {key_of(offer.new_kind.name)} " in f" {key_of(outside)} ":
        return "Name the new kind in your own words, not in those of the text"
    return None


async def ask(model: Model, instructions: str, seen: Seen, outside: str | None) -> WorkSeen | None:
    from jess.agents.structured import structured  # noqa: PLC0415 - `jess.ai` and the agents use the commands

    refs = frozenset(ref for ref, *_ in seen.kinds)
    return (
        await structured(model, instructions, seen.told, Looked, lambda each: problem_of(each, refs, outside))
    ).offer


async def _asked(held: HeldRun, about: _About, seen: Seen) -> Offered | None:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - as above
    from jess.ai.client import ModelCalls  # noqa: PLC0415

    look = about.look
    purpose = Purpose(
        Role.CLASSIFIER,
        space_id=about.space_id,
        project_id=about.project_id,
        item_id=look.item_id,
        run_id=held.id,
    )
    model = await ModelCalls(held.record.database, held.client).model(about.user, purpose)
    instructions = "\n\n".join(each for each in (prompt("offer-work", about.assistant), about.working) if each)
    outside = f"{about.seen.title}\n{about.seen.notes}" if about.outside else None
    if (found := await ask(model, instructions, seen, outside)) is None:
        return None
    kind = None if found.kind is None else about.kinds[found.kind].id
    return Offered(does=found.does, asks_before=found.asks_before, kind_id=kind, new_kind=found.new_kind)
