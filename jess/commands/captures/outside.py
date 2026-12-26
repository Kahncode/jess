"""What is counted of a thing found in outside material: the kind it was proposed as, and what you did with it."""

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.placing import NoSpaceError, Placing
from jess.commands.captures.reading import Reading
from jess.commands.learning.answers import Answer, note_answer
from jess.commands.learning.trusting import Adding
from jess.db.capture_models import Capture, CaptureThing


async def adding_of(session: AsyncSession, capture: Capture, reading: Reading) -> Adding | None:
    """The kind of adding it is, and in which space. None: it is no kind you could allow, or you have no space yet."""
    try:
        space_id = await Placing(session, capture).space_of(reading)
    except NoSpaceError:
        return None
    adding = Adding(space_id=space_id, source=capture.source, kind=reading.what)
    return adding if adding.is_known else None


async def answered(session: AsyncSession, capture: Capture, thing: CaptureThing, answer: Answer) -> Adding | None:
    """Count what you did with it. Nothing for your own words, which are never proposed."""
    if not capture.outside:
        return None
    adding = await adding_of(session, capture, Reading.model_validate(thing.reading))
    if adding is not None:
        await note_answer(session, thing.id, answer, space_id=adding.space_id, source=adding.source, kind=adding.kind)
    return adding
