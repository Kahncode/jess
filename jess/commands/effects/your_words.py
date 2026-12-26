"""What is in your own words: the messages a run answers and the titles of your events, without what a run or others wrote."""

import re
from collections.abc import Collection
from uuid import UUID

from sqlalchemy import Text, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.calendar_models import CalendarEventRow
from jess.db.chat_models import Message
from jess.db.effect_models import EffectRow


async def your_words(session: AsyncSession, run_id: UUID | None) -> list[str]:
    """
    Of each message it answers, the oldest first. Empty for a run that answers none.

    Jess writes some messages for you, around your answer to a card: an empty text is one with no word of yours.
    """
    if run_id is None:
        return []
    own = select(func.coalesce(Message.own_words, Message.text))
    own = own.where(Message.run_id == run_id, Message.author == "you").order_by(Message.id)
    return list((await session.execute(own)).scalars())


async def titled_by_you(session: AsyncSession, events: Collection[CalendarEventRow]) -> set[UUID]:
    """
    Those whose title is your own words, by their ids in Jess.

    The calendars' copy tells someone else's words from yours, but takes what Jess wrote through your account for yours.
    The journal of effects has each title a run gave to an event, or to the series it is a date of, however it ended.
    """
    yours = [each for each in events if not each.untrusted and not each.made_by_jess]
    written: dict[str, list[str]] = {}
    ids = {each for event in yours for each in (event.external_id, event.series_id) if each}
    changed = EffectRow.arguments["event_id"].astext
    # One it created has the effect's id as its own (`CreateEvent`)
    created = func.replace(cast(EffectRow.id, Text), "-", "")
    query = select(changed, created, EffectRow.arguments["new_title"].astext, EffectRow.arguments["name"].astext)
    for event_id, own_id, new_title, name in (
        await session.execute(query.where(or_(changed.in_(ids), created.in_(ids))))
    ).all():
        # `name` is the title of a new event, and what an existing one was called
        if (title := name if event_id is None else new_title) is not None:
            written.setdefault(event_id or own_id, []).append(title)
    return {
        event.id
        for event in yours
        if not any(
            title == event.title or names(event.title, title)
            for each in (event.external_id, event.series_id)
            for title in written.get(each or "", ())
        )
    }


def names(text: str, title: str) -> bool:
    """Whether the text has the whole title in it, however it is cased and punctuated."""
    whole = _words(title)
    return bool(whole) and f" {whole} " in f" {_words(text)} "


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))
