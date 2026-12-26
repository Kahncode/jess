"""Captures with something in them, for the examples of the commands that sort them (`Command.example`)."""

import uuid
from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.adding import NewText, add_text
from jess.commands.captures.asking import things_of
from jess.commands.captures.queueing import HELD_BACK, cant_sort
from jess.commands.captures.reading import Changes, Reading, ReadingChoice, ReadingWait, Unclear, What
from jess.commands.captures.sorting import ProposeThings, SortCapture
from jess.commands.captures.views import Outcome, Source
from jess.commands.items.common import Mode, Preset
from jess.commands.items.create import example_item, example_space
from jess.commands.items.labels import CreateLabel
from jess.commands.layer import Actor, execute

_CALL = Changes(title="Call Marc", mode=Mode.CALL, estimate_min=15)
_WRITE = Changes(title="Write to Marc", mode=Mode.EMAIL, estimate_min=10)
_ASKED = Unclear(
    title="What about Marc?",
    options=(ReadingChoice(label="Call him", changes=_CALL), ReadingChoice(label="Write", changes=_WRITE)),
)


async def _capture(session: AsyncSession, words: str, source: Source) -> UUID:
    new = NewText(id=uuid.uuid7(), text=words, space_id=await example_space(session))
    return (await add_text(session, new, source)).value.id


async def example_sorting(session: AsyncSession) -> tuple[UUID, tuple[Reading, ...]]:
    """A line whose item becomes a task of a new project, then each other thing there can be."""
    there = await example_item(session, "Renew the insurance")
    about = await example_item(session, "Boiler", preset=Preset.PROJECT)
    label = (await execute(session, CreateLabel(name=f"Home {uuid.uuid4().hex[:8]}"), actor=Actor.YOU)).value.id
    task = Reading(
        said="paint the kitchen",
        what=What.TASK,
        title="Paint the kitchen",
        notes="Two coats.",
        new_project="Kitchen",
        label_ids=(label,),
        due=date(2027, 3, 1),
        for_this_week=True,
        estimate_min=120,
        address="Rue Haute 12, 1000 Exampleton",
    )
    wait = ReadingWait(who="Ada", what="The keys", chase_on=date(2027, 1, 8))
    readings = (
        task,
        Reading(said="insurance", what=What.TASK, title="Insurance", due=date(2027, 2, 1), same_as=there.id),
        Reading(said="Ada has the keys", what=What.WAITING, title="Get the keys", wait=wait),
        Reading(said="learn the cello", what=What.SOMEDAY, title="Learn the cello"),
        Reading(said="the boiler is a Contoso", what=What.NOTE, title="It is a Contoso", project_id=about.id),
        Reading(said="Marc", what=What.TASK, title="Marc", questions=(_ASKED,)),
        Reading(said="hm", what=What.NOTHING, title="Hm"),
    )
    return await _capture(session, "paint the kitchen", Source.TYPED), readings


async def example_proposing(session: AsyncSession) -> tuple[UUID, tuple[Reading, ...]]:
    capture_id = await _capture(session, "Bring the forms on Friday. Marc.", Source.SHARED)
    readings = (
        Reading(said="Bring the forms", what=What.TASK, title="Bring the forms", due=date(2027, 1, 8)),
        Reading(said="Marc", what=What.TASK, title="Marc", questions=(_ASKED,)),
    )
    return capture_id, readings


async def example_proposed(session: AsyncSession) -> UUID:
    capture_id, readings = await example_proposing(session)
    await execute(session, ProposeThings(capture_id=capture_id, readings=readings), actor=Actor.JESS)
    return capture_id


async def example_asked(session: AsyncSession) -> UUID:
    """A thing that waits for an answer."""
    capture_id = await _capture(session, "Marc", Source.TYPED)
    reading = Reading(said="Marc", what=What.TASK, title="Marc", questions=(_ASKED,))
    await execute(session, SortCapture(capture_id=capture_id, readings=(reading,)), actor=Actor.JESS)
    return (await things_of(session, capture_id, Outcome.ASKED))[0].id


async def example_held(session: AsyncSession, words: str) -> UUID:
    """Something shared that seems to give orders, so it isn't sorted."""
    capture_id = await _capture(session, words, Source.SHARED)
    await cant_sort(session, capture_id, HELD_BACK)
    return capture_id
