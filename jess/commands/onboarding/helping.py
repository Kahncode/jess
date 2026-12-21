"""
What to help with (features §4b): your spaces and the labels of the parts of your life to make room for, chosen at once.

Given the whole choice, it adds what is new and removes what you no longer chose, matching names whatever their case:
going through it again adds nothing twice and keeps what you left as it was. A space is removed only while empty, and
labels removed leave their items as they are. One change set, so one undo.
"""

import uuid
from typing import Annotated, Self

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.labels import CreateLabel, LabelName, LabelState, RemoveLabel
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.spaces import CreateSpace, RemoveSpace, SpaceName
from jess.db.models import Label, Space


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _unique(names: list[str]) -> list[str]:
    """The names, each once whatever its case, in their order."""
    seen: dict[str, str] = {}
    for name in names:
        seen.setdefault(name.lower(), name)
    return list(seen.values())


class ChooseHelp(Command[None]):
    """Your spaces and labels as chosen: at least one space."""

    command = "onboarding.choose_help"
    spaces: Annotated[list[SpaceName], Field(min_length=1, max_length=100)]
    labels: Annotated[list[LabelName], Field(max_length=500)]

    async def apply(self, session: AsyncSession) -> Done[None]:
        spaces = dict((await session.execute(select(Space.name, Space.id).with_for_update())).all())
        query = select(Label.name, Label.id).where(Label.state == LabelState.IN_USE).with_for_update()
        labels = dict((await session.execute(query)).all())
        wanted_spaces, wanted_labels = _unique(self.spaces), _unique(self.labels)
        lower_spaces = {name.lower() for name in spaces}
        lower_labels = {name.lower() for name in labels}
        added_spaces = [name for name in wanted_spaces if name.lower() not in lower_spaces]
        added_labels = [name for name in wanted_labels if name.lower() not in lower_labels]
        # Added first, so a space is never the last one when another goes
        for name in added_spaces:
            await CreateSpace(name=name).apply(session)
        for name in added_labels:
            await CreateLabel(name=name).apply(session)
        kept = {name.lower() for name in wanted_spaces}
        gone_spaces = [name for name in spaces if name.lower() not in kept]
        for name in gone_spaces:
            await RemoveSpace(space_id=spaces[name]).apply(session)
        kept = {name.lower() for name in wanted_labels}
        gone_labels = [name for name in labels if name.lower() not in kept]
        for name in gone_labels:
            await RemoveLabel(label_id=labels[name]).apply(session)
        parts = [
            f"added {_names(added_spaces)}" if added_spaces else "",
            f"removed {_names(gone_spaces)}" if gone_spaces else "",
            f"added the labels {_names(added_labels)}" if added_labels else "",
            f"removed the labels {_names(gone_labels)}" if gone_labels else "",
        ]
        said = ", ".join(part for part in parts if part)
        return Done(f"{said[:1].upper()}{said[1:]}" if said else "Nothing changed", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        suffix = uuid.uuid4().hex[:8]
        gone = (await execute(session, CreateSpace(name=f"Garden {suffix}"), actor=Actor.YOU)).value.name
        gone_label = (await execute(session, CreateLabel(name=f"Old hobby {suffix}"), actor=Actor.YOU)).value.name
        # What there is already stays, but for the two just made; one space and one label are new
        spaces = [name for name in (await session.execute(select(Space.name))).scalars() if name != gone]
        query = select(Label.name).where(Label.state == LabelState.IN_USE, Label.name != gone_label)
        labels = list((await session.execute(query)).scalars())
        return cls(spaces=[*spaces, f"Studio {suffix}"], labels=[*labels, f"Learning {suffix}"])
