"""
Proposing how to measure a goal you add (D204): one typed call of a model with no tool, then a card.

The worker's pass finds the goals that are new and have no measure. Nothing is set before your yes: the card keeps what
each of its answers would set, which code builds from the typed answer and writes the words of.
"""

from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.costs.ledger import Purpose, limit_reached
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.goals.cards import proposal_card
from jess.commands.goals.common import MeasureName, Method, Number, Unit, proposal_matter
from jess.commands.goals.measuring import NewMeasure
from jess.commands.goals.work import GOALS
from jess.commands.injection.origins import outside_items
from jess.commands.items.common import OPEN_STATUSES, ReviewRhythm, get_item
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.mcp.apis.asking import check_arguments
from jess.commands.mcp.using import Usable, usable_tools
from jess.commands.models.roles import Role, model_for
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.goal_models import Measure, MeasureProposal
from jess.db.item_models import Item
from jess.db.models import Decision
from jess.db.time_models import Run
from jess.db.user import require_user

# It may still be given one where it is added, as in a chat
_SETTLED = timedelta(minutes=2)
# Older ones have what they have: this is for a goal that is added
_NEW = timedelta(days=1)
_MOST_TRIES = 3
_MOST_AT_ONCE = 2
_NOTES_READ, _TOOLS_TOLD, _TOOL_TOLD = 4_000, 30, 600
_COMMANDS = frozenset({RaiseDecision.command})


async def propose_measures(session: AsyncSession) -> None:
    """The worker's pass."""
    query = (
        select(Item, MeasureProposal.tries)
        .outerjoin(MeasureProposal, MeasureProposal.item_id == Item.id)
        .outerjoin(Run, Run.id == MeasureProposal.run_id)
        .where(Item.preset.in_(GOALS), Item.state == "active", Item.status.in_(OPEN_STATUSES))
        .where(Item.created_at.between(func.now() - _NEW, func.now() - _SETTLED), Item.jess_paused.is_(False))
        .where(~exists().where(Measure.item_id == Item.id))
        .where(
            or_(
                MeasureProposal.item_id.is_(None),
                (Run.status != "running")
                & or_(Run.status == "interrupted", Run.result == RunResult.FAILED)
                & (MeasureProposal.tries < _MOST_TRIES),
            )
        )
        .order_by(Item.id)
        .limit(_MOST_AT_ONCE)
    )
    found = (await session.execute(query)).all()
    if not found or await model_for(session, Role.CLASSIFIER) is None:
        return
    for item, tries in found:
        if await limit_reached(session, Purpose(Role.CLASSIFIER, item_id=item.id)) is not None:
            continue
        new = NewRun(RunKind.MODEL, "background", item_id=item.id, tainted=item.tainted)
        run_id = await queue_run(session, propose_measure, new)
        values = {"item_id": item.id, "user_id": await require_user(session), "run_id": run_id}
        adding = insert(MeasureProposal).values(**values, tries=(tries or 0) + 1)
        again = {"run_id": run_id, "tries": adding.excluded.tries}
        await session.execute(adding.on_conflict_do_update(index_elements=["item_id"], set_=again))


class How(StrEnum):
    TOOL = "tool"
    PAGE = "page"
    TASKS = "tasks"
    ASKED = "asked"


class Way(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: MeasureName
    unit: Unit | None = None
    start: Number | None = None
    target: Number
    how: How
    tool: str | None = None
    arguments: dict[str, Any] | None = None
    page: str | None = None
    every: ReviewRhythm | None = None

    def measure(self, tools: dict[str, Usable]) -> NewMeasure:
        """Raises a `ValueError` or a `CommandError` when what it says doesn't make one."""
        about = {"name": self.name, "unit": self.unit, "start": self.start, "target": self.target}
        if self.how is How.ASKED:
            return NewMeasure(**about, method=Method.ASKED, asked_every=self.every)
        if self.how is How.TASKS:
            return NewMeasure(**about, method=Method.DERIVED)
        if self.how is How.PAGE:
            return NewMeasure(**about, method=Method.SCRIPT, page=self.page)
        if (usable := tools.get(self.tool or "")) is None:
            msg = "`tool` is the short name of a tool you were given, such as T1"
            raise ValueError(msg)
        check_arguments(usable.pin, self.arguments or {})
        return NewMeasure(**about, method=Method.SCRIPT, tool_id=usable.tool_id, arguments=self.arguments or {})


class Ways(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ways: Annotated[list[Way], Field(max_length=3)] = []


@dataclass(frozen=True)
class _About:
    user: UUID
    item: Item
    # By the short name the model is told
    tools: dict[str, Usable]
    # Its words may be someone else's
    outside: bool

    def told(self, title: str, notes: str) -> str:
        item = self.item
        until, since = item.time_box_end or item.due, item.time_box_start
        parts = [f"The goal: {title}", f"Its notes:\n{notes}" if notes.strip() else ""]
        parts += [f"From {since}" if since else "", f"To be reached by {until}" if until else "It has no date."]
        parts += [_as_told(ref, each) for ref, each in self.tools.items()]
        return "\n\n".join(each for each in parts if each)


def _as_told(ref: str, usable: Usable) -> str:
    pin = usable.pin
    return f"{ref}: {pin.title}, in {usable.service}. {pin.description[:_TOOL_TOLD]}\nIt takes: {pin.input}"


@agent_job(name="goals.propose")
async def propose_measure(held: HeldRun) -> Outcome:
    async with held.record.transaction() as session:
        about = await _read(session, held)
    if about is None:
        return Outcome(result=RunResult.SILENT, output="It is measured already")
    try:
        found = await _asked(held, about)
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=str(error))
    ways = [each.measure(about.tools) for each in found.ways]
    if not ways:
        return Outcome(result=RunResult.SILENT, output="The work done says it best")
    services = {each.tool_id: each.service for each in about.tools.values()}
    async with held.work(_COMMANDS).transaction() as session:
        if await _is_settled(session, about.item.id):
            return Outcome(result=RunResult.SILENT, output="It is measured already")
        await execute(session, proposal_card(about.item, ways, services, outside=about.outside), actor=Actor.JESS)
    return Outcome(result=RunResult.DELIVER, output="Asked how to measure it")


async def _is_settled(session: AsyncSession, item_id: UUID) -> bool:
    item = await get_item(session, item_id)
    measured = await session.scalar(select(exists().where(Measure.item_id == item_id)))
    asked = await session.scalar(select(exists().where(Decision.matter_key == proposal_matter(item_id))))
    return item.status not in OPEN_STATUSES or bool(measured or asked)


async def _read(session: AsyncSession, held: HeldRun) -> _About | None:
    from jess.tools.loaded import Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    assert held.item_id is not None  # noqa: S101 - `propose_measures` names it
    if await _is_settled(session, held.item_id):
        return None
    item = await get_item(session, held.item_id)
    outside = bool(await outside_items(session, (), {item.id}))
    await record_sources(session, held.id, Loaded(items={item.id}, whole={item.id}, untrusted=outside))
    # Someone else's words choose nothing to read
    usable = [] if outside else await usable_tools(session, space_id=item.space_id)
    reads = [each for each in usable if not each.pin.acts][:_TOOLS_TOLD]
    tools = {f"T{at}": each for at, each in enumerate(reads, start=1)}
    return _About(await require_user(session), item, tools, outside)


def problem_of(answer: Ways, tools: dict[str, Usable], words: str | None) -> str | None:
    """What is wrong with it, for the model. `words`: yours, where a page's address may stand. None: someone else's."""
    from jess.web.addresses import addresses_in, checked, spellings  # noqa: PLC0415 - the web uses the commands

    given = set() if words is None else {each for found in addresses_in(words) for each in spellings(found)}
    for way in answer.ways:
        try:
            way.measure(tools)
            if way.how is How.PAGE and not given & set(spellings((way.page or "").strip())):
                return "`page` is an address that stands in the goal's own words. Without one, choose another `how`"
            if way.how is How.PAGE:
                checked((way.page or "").strip())
        except (ValueError, CommandError) as error:
            return f"{way.name}: {error}"
    return None


async def _asked(held: HeldRun, about: _About) -> Ways:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.assistant import assistant_name  # noqa: PLC0415
    from jess.db.database import data_root  # noqa: PLC0415

    item = about.item
    title, notes = item.title, item.body[:_NOTES_READ]
    if about.outside:
        title, notes = await _marked(held, item, notes)
    async with held.record.transaction() as session:
        name = await assistant_name(session, data_root(session))
    purpose = Purpose(Role.CLASSIFIER, space_id=item.space_id, item_id=item.id, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(about.user, purpose)
    words = None if about.outside else f"{item.title}\n{item.body}"
    return await structured(
        model,
        prompt("measure-goal", name),
        about.told(title, notes),
        Ways,
        lambda each: problem_of(each, about.tools, words),
    )


class NotCheckedError(CommandError):
    code = "not_checked"

    def __init__(self) -> None:
        super().__init__("I couldn't read the words that came from outside")


async def _marked(held: HeldRun, item: Item, notes: str) -> tuple[str, str]:
    """Someone else's words, once nothing in them seems to give orders."""
    from jess.commands.decisions.beside import FoundIn  # noqa: PLC0415 - as below
    from jess.commands.injection.checked import Verdict  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415 - it uses models, which use the commands

    gate, place = Gate(held), FoundIn(place="item", id=item.id, name=item.title)
    texts = [each for each in (item.title, notes) if each.strip()]
    verdict = (await gate.verdicts({place: texts}))[place]
    if verdict is not Verdict.CLEAR:
        raise NotCheckedError
    return gate.say(item.title, verdict), gate.say(notes, verdict) if notes.strip() else ""
