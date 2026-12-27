"""One review for a capture (features §5): what was added, matched, asked and proposed, and Undo all."""

from collections.abc import Collection, Mapping
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.calendars.undoing import undo_change_set
from jess.commands.captures.asking import QUESTION, things_of
from jess.commands.captures.reading import Reading
from jess.commands.captures.views import CaptureState, CaptureView, Outcome, read_capture
from jess.commands.changes import read_changes
from jess.commands.decisions.views import DecisionState, DecisionView, card_view, database_now
from jess.commands.items.common import OriginKind, Preset
from jess.commands.items.lists import ItemSummary, listed, summaries
from jess.commands.layer import Actor, CommandError
from jess.commands.secrets.client import SecretsClient
from jess.commands.sources.views import SourcePassage, as_passage, thread_links
from jess.db.capture_models import Capture
from jess.db.models import ChangeSet, Decision, Item, PlannedBlock
from jess.db.source_models import SourceRow, SourceSegment

# The tables whose new rows something later may follow from
_OF = ("items", "decisions")


class PassageOf(BaseModel):
    """Where a thing was said, for one a source gone through led to."""

    source_id: UUID
    segment_id: UUID
    name: str
    # Where in it: "Page 3"
    label: str
    excerpt: str
    # To the passage of a file, or the thread in its mailbox
    link: str


class ThingView(BaseModel):
    id: UUID
    outcome: Outcome
    # How Jess read it. Once there is an item, that says what it is now
    reading: Reading
    item: ItemSummary | None
    # What is still asked about it, each answered or left for later as any card
    questions: list[DecisionView]
    # None too once its source was deleted
    passage: PassageOf | None
    # The project it goes with, to group them by: its item's, else as it was read
    project_id: UUID | None


class ReviewView(BaseModel):
    capture: CaptureView
    # What Undo all takes back; none before it was sorted, or once undone
    change_set_id: UUID | None
    # In the order they were said
    things: list[ThingView]


class NothingToUndoError(CommandError):
    code = "not_sorted"

    def __init__(self) -> None:
        super().__init__("I didn't sort this, or it was undone already")


async def read_review(session: AsyncSession, capture_id: UUID) -> ReviewView:
    capture, things = await read_capture(session, capture_id), await things_of(session, capture_id)
    ids = [each.item_id for each in things if each.item_id is not None]
    rows = [(item, wait) for item, wait in await session.execute(listed().where(Item.id.in_(ids)))]
    items = {each.id: each for each in await summaries(session, rows)}
    asked = select(Decision).where(
        Decision.kind == QUESTION, Decision.state == DecisionState.OPEN, Decision.item_id.in_(ids)
    )
    cards = [
        card_view(row, await database_now(session))
        for row in (await session.execute(asked.order_by(Decision.id))).scalars()
    ]
    readings = {each.id: Reading.model_validate(each.reading) for each in things}
    passages = await _passages(session, readings.values())
    projects = await _projects(session, readings.values())
    return ReviewView(
        capture=capture,
        change_set_id=await _change_set(session, capture),
        things=[
            ThingView(
                id=each.id,
                outcome=Outcome(each.outcome),
                reading=(reading := readings[each.id]),
                item=items.get(each.item_id) if each.item_id else None,
                questions=[card for card in cards if f":{each.id}:" in card.matter_key],
                passage=_passage(reading, passages),
                project_id=reading.project_id or projects.get(each.item_id or reading.same_as),
            )
            for each in things
        ],
    )


async def _passages(session: AsyncSession, readings: Collection[Reading]) -> dict[UUID, SourcePassage]:
    ids = {each.source.segment_id for each in readings if each.source is not None}
    query = select(SourceRow.name, SourceSegment).join(SourceRow, SourceRow.id == SourceSegment.source_id)
    rows = (await session.execute(query.where(SourceSegment.id.in_(ids)))).all() if ids else []
    links = await thread_links(session, {row.SourceSegment.source_id for row in rows})
    return {
        row.SourceSegment.id: as_passage(row.name, row.SourceSegment, links.get(row.SourceSegment.source_id))
        for row in rows
    }


def _passage(reading: Reading, passages: Mapping[UUID, SourcePassage]) -> PassageOf | None:
    if reading.source is None or (there := passages.get(reading.source.segment_id)) is None:
        return None
    where = {"name": there.name, "label": there.label, "link": there.link}
    return PassageOf(source_id=there.source_id, segment_id=there.passage_id, excerpt=reading.said, **where)


async def _projects(session: AsyncSession, readings: Collection[Reading]) -> dict[UUID | None, UUID | None]:
    """Of each task news is about, the project it is in."""
    ids = {each.same_as for each in readings if each.same_as is not None}
    project = aliased(Item)
    query = select(Item.id, project.id).join(project, project.id == Item.parent_id)
    query = query.where(Item.id.in_(ids), project.preset == Preset.PROJECT)
    return {row[0]: row[1] for row in await session.execute(query)} if ids else {}


async def _change_set(session: AsyncSession, capture: CaptureView) -> UUID | None:
    if capture.state is not CaptureState.SORTED:
        return None
    # One that changed nothing, as a picture with nothing in it, isn't in Activity
    query = select(Capture.change_set_id).join(ChangeSet, ChangeSet.id == Capture.change_set_id)
    return (await session.execute(query.where(Capture.id == capture.id))).scalar_one_or_none()


async def undo_sorting(session: AsyncSession, client: SecretsClient, capture_id: UUID, now: datetime) -> UUID:
    """
    Take back what sorting it did, and that alone, with the times its new tasks were given by themselves since.

    A question left for later goes too: it is still the one asked. Refused as any undo once you changed something of it.
    """
    change_set_id = await _change_set(session, await read_capture(session, capture_id))
    if change_set_id is None:
        raise NothingToUndoError
    for each in await _follows(session, change_set_id):
        await undo_change_set(session, client, each, actor=Actor.YOU, now=now)
    return await undo_change_set(session, client, change_set_id, actor=Actor.YOU, now=now)


async def _follows(session: AsyncSession, change_set_id: UUID) -> list[UUID]:
    """The change sets that only gave a time to what it added, split it, or left its cards for later, the newest first."""
    changes = (await read_changes(session, [change_set_id])).get(change_set_id, [])
    added = {
        name: {each.row_id for each in changes if each.table_name == name and each.kind == "added"} for name in _OF
    }
    steps = await _steps_of(session, added["items"])
    planned = select(PlannedBlock.id).where(PlannedBlock.item_id.in_(added["items"] | steps))
    there = set((await session.execute(planned)).scalars())
    undoing = aliased(ChangeSet)
    query = select(ChangeSet.id).where(
        ChangeSet.command.in_(("plan.write", "decisions.dismiss", "items.split")), ChangeSet.id > change_set_id
    )
    query = query.where(ChangeSet.undoes.is_(None), ~exists().where(undoing.undoes == ChangeSet.id))
    later = list((await session.execute(query.order_by(ChangeSet.id.desc()))).scalars())
    wrote = await read_changes(session, later)

    def only(key: UUID, table: str, ours: set[UUID]) -> bool:
        rows = {each.row_id for each in wrote.get(key, []) if each.table_name == table}
        return bool(rows) and rows <= ours

    ours = (("blocks", there), ("decisions", added["decisions"]), ("items", steps))
    return [each for each in later if any(only(each, table, rows) for table, rows in ours)]


async def _steps_of(session: AsyncSession, items: set[UUID]) -> set[UUID]:
    """Those Jess split what it added into by itself."""
    query = select(Item.id).where(Item.parent_id.in_(items), Item.origin_kind == OriginKind.JESS_BREAKDOWN)
    return set((await session.execute(query)).scalars())
