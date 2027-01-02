"""What a capture is read beside: your projects, labels, windows and places, and the open items it may speak of."""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.captures.interpreting import Known, Named
from jess.commands.captures.matching import OpenItem, open_items, shortlist
from jess.commands.injection.origins import label_is_outside
from jess.commands.items.common import Preset
from jess.commands.items.labels import LabelState
from jess.commands.items.projects import nearest_project
from jess.commands.learning.areas import areas_named
from jess.commands.learning.lengths import usual_lengths
from jess.commands.objectives.weeks import WEEK, in_formats
from jess.commands.people.naming import everyone
from jess.commands.scheduling.windows import list_windows
from jess.commands.settings import read_settings
from jess.db.capture_models import Capture
from jess.db.models import Label, Place

_MOST_PROJECTS, _MOST_LABELS = 200, 200
_NEAR = timedelta(days=3)


@dataclass(frozen=True)
class Beside:
    """What the model is told, and what came close but is kept from it: a run that reads it could only propose."""

    known: Known
    shown: frozenset[UUID]
    # Everything open then, shown or not
    there: frozenset[UUID]


async def known_for(session: AsyncSession, capture: Capture, also: Collection[UUID] = ()) -> Beside:
    """
    Beside your own words, only what is yours: an item whose words came from outside is matched by code alone, and such a label left out.

    Reading one would taint the run (tech §1.3), which could then add nothing. `also`: tasks close to what was found.
    """
    without = () if capture.item_id is None else (capture.item_id,)
    everything = await open_items(session, without=without)
    readable = [each for each in everything if capture.outside or not each.tainted]
    projects = [each for each in readable if each.preset == Preset.PROJECT][:_MOST_PROJECTS]
    tasks = [each for each in readable if each.preset != Preset.PROJECT]
    # A picture has no words yet: the newest
    near = list(dict.fromkeys([*(each for each in tasks if each.id in also), *shortlist(capture.text or "", tasks)]))
    labels = select(Label.id, Label.name, label_is_outside()).where(Label.state == LabelState.IN_USE)
    if not capture.outside:
        labels = labels.where(~label_is_outside())
    named = [Named(*row) for row in await session.execute(labels.order_by(Label.id).limit(_MOST_LABELS))]
    zone, settings = await zone_or_utc(session), await read_settings(session)
    today = capture.created_at.astimezone(zone).date()
    known = Known(
        projects=refs("P", as_named(projects)),
        items=refs("I", as_named(near)),
        labels=refs("L", named),
        windows=refs("W", [Named(each.id, each.name) for each in await list_windows(session)]),
        places=await _places(session),
        people=await everyone(session),
        areas=await areas_named(session),
        usual=await usual_lengths(session),
        typed_project=await nearest_project(session, capture.project_id),
        today=today,
        week_ends=await in_formats(session, today - _NEAR) + WEEK - timedelta(days=1),
        zone=zone.key,
        language=settings.locale,
    )
    shown = frozenset(each.id for each in (*projects, *near))
    return Beside(known, shown, frozenset(each.id for each in everything))


def as_named(items: Iterable[OpenItem]) -> list[Named]:
    return [Named(each.id, " ".join(each.title.split()), outside=each.tainted) for each in items]


def refs(letter: str, named: Iterable[Named]) -> dict[str, Named]:
    return {f"{letter}{number}": each for number, each in enumerate(named, start=1)}


async def _places(session: AsyncSession) -> dict[str, UUID]:
    """By a contact's name, or by the words you found it with on Google Maps."""
    query = select(func.coalesce(Place.name, Place.address), Place.id).where(Place.source_ref.is_not(None))
    rows = (await session.execute(query.order_by(Place.id))).all()
    return {" ".join(name.casefold().split()): place_id for name, place_id in rows}
