"""
What a part of an import comes to (tech §4.8): its things and its questions, and one card for all of them.

A run's end is one command: a part that was cut before it has nothing, and is gone through again. At most three cards
wait for you: a part past those is `prepared`, and has its card once you answered one.
"""

import uuid
from collections.abc import Collection, Sequence
from datetime import timedelta
from typing import Annotated, Self
from uuid import UUID

from pydantic import Field
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmPayload
from jess.commands.decisions.views import database_now
from jess.commands.importing import in_chat
from jess.commands.importing.becoming import NewCard, NoteBecomes
from jess.commands.importing.grouping import NewPart
from jess.commands.importing.moving import CARD, MATTER, MOST_CARDS, held, note, parts_of, queue_next
from jess.commands.imports.deciding import Decided, decide
from jess.commands.imports.views import Decision, get_import
from jess.commands.layer import Command, CommandError, Done, NotFoundError
from jess.db.fencing import RunStoppedError
from jess.db.import_models import ImportPiece
from jess.db.import_part_models import ImportPart, ImportQuestion, ImportThing

# A suggestion that waits as long as it takes: this only says where the Inbox lists it
CARD_WITHIN = timedelta(days=2)
_TITLE = 120


class PartNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such part of an import")


class LostPieceError(CommandError):
    """A mistake in code: every piece ends somewhere, or nothing is written."""

    code = "lost_piece"

    def __init__(self) -> None:
        super().__init__("A piece of this import is in no part")


async def get_part(session: AsyncSession, part_id: UUID, *, lock: bool = False) -> ImportPart:
    """`lock`: its chat's row and its import's first, as whoever moves an import does."""
    query = select(ImportPart).where(ImportPart.id == part_id).execution_options(populate_existing=True)
    if (part := (await session.execute(query)).scalar_one_or_none()) is None:
        raise PartNotFoundError
    if not lock:
        return part
    await held(session, part.import_id)
    return (await session.execute(query.with_for_update())).scalar_one()


async def pieces_of(session: AsyncSession, part_id: UUID) -> list[ImportPiece]:
    query = select(ImportPiece).where(ImportPiece.part_id == part_id).order_by(ImportPiece.id)
    return list((await session.execute(query)).scalars())


async def things_of(session: AsyncSession, part_id: UUID) -> list[ImportThing]:
    query = select(ImportThing).where(ImportThing.part_id == part_id).order_by(ImportThing.position)
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


async def paths_of(session: AsyncSession, things: Sequence[ImportThing]) -> dict[UUID, str]:
    """Where their pieces are in the dump. One may be another part's too."""
    return await paths_by_id(session, {piece_id for each in things for piece_id in each.piece_ids})


async def paths_by_id(session: AsyncSession, ids: Collection[UUID]) -> dict[UUID, str]:
    query = select(ImportPiece.id, ImportPiece.path).where(ImportPiece.id.in_(ids))
    return {each.id: each.path for each in await session.execute(query)}


async def questions_of(session: AsyncSession, part_id: UUID) -> list[ImportQuestion]:
    query = select(ImportQuestion).where(ImportQuestion.part_id == part_id).order_by(ImportQuestion.position)
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


async def part_of_thing(session: AsyncSession, thing_id: UUID) -> UUID:
    query = select(ImportThing.part_id).where(ImportThing.id == thing_id)
    return (await session.execute(query)).scalar_one()


async def part_of_question(session: AsyncSession, question_id: UUID) -> UUID:
    query = select(ImportQuestion.part_id).where(ImportQuestion.id == question_id)
    return (await session.execute(query)).scalar_one()


class GroupPieces(Command[None]):
    """The parts of an import, and what is left out of all of them: every piece that waits is in one, once."""

    command = "imports.group"
    final = True
    import_id: UUID
    run_id: UUID
    page: str
    parts: tuple[NewPart, ...]
    left_out: tuple[tuple[str, tuple[UUID, ...]], ...] = ()

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await held(session, self.import_id)
        if row.going not in {"grouping", "paused"} or row.go_run_id != self.run_id:
            raise RunStoppedError
        from jess.commands.importing.looking import to_group  # noqa: PLC0415 - it reads the dump

        there = [each.id for each in await to_group(session, row.id)]
        said = [each for part in self.parts for each in part.piece_ids]
        said += [each for _, pieces in self.left_out for each in pieces]
        if len(said) != len(there) or set(said) != set(there):
            raise LostPieceError
        for position, part in enumerate(self.parts):
            values = part.model_dump(mode="json", include={"kind", "title", "columns"})
            new = {"id": uuid.uuid7(), "user_id": row.user_id, "import_id": row.id, "position": position}
            await session.execute(insert(ImportPart).values(**new, **values))
            mine = update(ImportPiece).where(ImportPiece.id.in_(part.piece_ids))
            await session.execute(mine.values(part_id=new["id"]))
        out = [
            Decided(piece_id=each, decision=Decision.LEFT_OUT, reason=reason)
            for reason, pieces in self.left_out
            for each in pieces
        ]
        if out:
            await decide(session, out)
        going = "paused" if row.going == "paused" else "parts"
        await note(session, row.id, going=going, page=self.page, go_run_id=None, stuck=None, stuck_why=None, go_tries=0)
        await in_chat.end(session, self.run_id)
        await queue_next(session, row.id)
        return Done(f"Looked at what came from {row.source}: {len(self.parts)} parts", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_grouping  # noqa: PLC0415 - examples use the commands

        return cls.model_validate(await example_grouping(session))


class ProposePart(Command[None]):
    """What the run of a part found: nothing of it is made before your yes."""

    command = "imports.propose"
    final = True
    part_id: UUID
    run_id: UUID
    # One, or several when it came to more than one holds: each after the first is a part of its own from now on
    cards: Annotated[tuple[NewCard, ...], Field(min_length=1)]

    async def apply(self, session: AsyncSession) -> Done[None]:
        part = await get_part(session, self.part_id, lock=True)
        if part.state != "preparing" or part.run_id != self.run_id:
            raise RunStoppedError
        told = {each for card in self.cards for thing in card.things for each in thing.piece_ids}
        if told != {each.id for each in await pieces_of(session, part.id)}:
            raise LostPieceError
        parts = [part.id, *await self._more_parts(session, part)]
        for part_id, card in zip(parts, self.cards, strict=True):
            await self._write(session, part.user_id, part_id, card)
            await self._ask_who_wrote(session, part_id, card)
        ready = {"state": "prepared", "run_id": None, "failure": None, "why": None, "tries": 0, "next_try_at": None}
        await session.execute(update(ImportPart).where(ImportPart.id.in_(parts)).values(**ready))
        await in_chat.end(session, self.run_id)
        room = MOST_CARDS - await _waiting(session, part.import_id)
        for part_id in parts[: max(room, 0)]:
            await AskPart(part_id=part_id).apply(session)
        await queue_next(session, part.import_id)
        found = sum(len(each.things) for each in self.cards)
        return Done(f"Went through a part of an import: {found} things", None)

    async def _more_parts(self, session: AsyncSession, part: ImportPart) -> list[UUID]:
        """Right after it, before those not gone through yet, which move on. Each has the pieces its card starts."""
        more, of = len(self.cards) - 1, len(self.cards)
        if not more:
            return []
        after = update(ImportPart).where(ImportPart.import_id == part.import_id, ImportPart.position > part.position)
        await session.execute(after.values(position=ImportPart.position + more))
        started = {piece_id for thing in self.cards[0].things for piece_id in thing.piece_ids}
        found = []
        for number, card in enumerate(self.cards[1:], start=2):
            new = {"id": uuid.uuid7(), "user_id": part.user_id, "import_id": part.import_id}
            new |= {"position": part.position + number - 1, "title": _numbered(part.title, number, of)}
            await session.execute(insert(ImportPart).values(**new, kind=part.kind, columns=part.columns))
            mine = {piece_id for thing in card.things for piece_id in thing.piece_ids} - started
            await session.execute(update(ImportPiece).where(ImportPiece.id.in_(mine)).values(part_id=new["id"]))
            started |= mine
            found.append(new["id"])
        title = _numbered(part.title, 1, of)
        await session.execute(update(ImportPart).where(ImportPart.id == part.id).values(title=title))
        return found

    async def _write(self, session: AsyncSession, user_id: UUID, part_id: UUID, card: NewCard) -> None:
        shared = {"user_id": user_id, "part_id": part_id}
        for position, thing in enumerate(card.things):
            values = {"id": uuid.uuid7(), "position": position, "piece_ids": list(thing.piece_ids)}
            becomes = None if thing.becomes is None else thing.becomes.model_dump(mode="json")
            values |= {"becomes": becomes, "why": thing.why, "outcome": thing.outcome}
            await session.execute(insert(ImportThing).values(**shared, **values))
        for position, question in enumerate(card.questions):
            values = {"id": uuid.uuid7(), "position": position, **question.model_dump(mode="json", exclude_unset=True)}
            await session.execute(insert(ImportQuestion).values(**shared, **values))

    async def _ask_who_wrote(self, session: AsyncSession, part_id: UUID, card: NewCard) -> None:
        """Of the notes that may be yours: one from the web stays its page's claim."""
        from jess.commands.importing.authors import ask_who_wrote  # noqa: PLC0415 - it reads the questions

        may_be_yours = {
            piece_id
            for each in card.things
            if isinstance(each.becomes, NoteBecomes) and each.becomes.claimed_by is None
            for piece_id in each.piece_ids
        }
        part = await get_part(session, part_id)
        await ask_who_wrote(session, part, may_be_yours, (await get_import(session, part.import_id)).source)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_prepared  # noqa: PLC0415 - examples use the commands

        return cls.model_validate(await example_prepared(session))


def _numbered(title: str, number: int, of: int) -> str:
    return f"{title[:180].rstrip()} ({number} of {of})"


async def _waiting(session: AsyncSession, import_id: UUID) -> int:
    return sum(each.state == "asked" and each.answer is None for each in await parts_of(session, import_id))


class AskPart(Command[None]):
    """The one card of a part, once there is room for it."""

    command = "imports.ask"
    final = True
    part_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        part = await get_part(session, self.part_id, lock=True)
        if part.state != "prepared":
            return Done("Asked already", None)
        await session.execute(update(ImportPart).where(ImportPart.id == part.id).values(state="asked"))
        title = f'Keep "{part.title}"?'
        title = title if len(title) <= _TITLE else f'Keep "{part.title[: _TITLE - 9].rstrip()}…"?'
        card = RaiseDecision(
            kind=CARD,
            matter_key=f"{MATTER}{part.id}",
            payload=ConfirmPayload(title=title, yes_label="Keep", no_label="Skip"),
            decide_by=await database_now(session) + CARD_WITHIN,
        )
        await card.apply(session)
        return Done(f"Asked about a part of an import: {part.title}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_to_ask  # noqa: PLC0415 - examples use the commands

        return cls(part_id=await example_to_ask(session))
