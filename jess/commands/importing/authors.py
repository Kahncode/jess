"""
Who wrote the notes of a part (features §4b, D178): a question code asks, never a model.

Your answer alone makes a page your words. It is on the question itself, by the pieces it is about, so nothing a run may
write says it. "Some of each" asks again, by folder. What isn't answered counts as the old assistant's, or its source's.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from uuid import UUID

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.importing.becoming import KeptOption
from jess.commands.importing.proposing import paths_by_id, questions_of
from jess.db.import_part_models import ImportPart, ImportQuestion

_YOURS, _SOME = 0, 2
# As many as one part asks at once
_MOST_FOLDERS = 10
_NAME = 60


async def ask_who_wrote(session: AsyncSession, part: ImportPart, pieces: Collection[UUID], source: str) -> None:
    """Of all these notes at once."""
    if pieces:
        apart = len(_folders(await paths_by_id(session, pieces))) > 1
        options = [*_who(source), *([KeptOption(label="Some of each")] if apart else [])]
        await _ask(session, part, "Who wrote these notes?", options, sorted(pieces), position=0)


async def ask_by_folder(session: AsyncSession, part: ImportPart, asked: ImportQuestion, source: str) -> None:
    """After "Some of each": the same, of the notes of each folder."""
    if asked.written_pieces is None or asked.answer != _SOME:
        return
    path_of = await paths_by_id(session, asked.written_pieces)
    there = len(await questions_of(session, part.id))
    for number, (name, pieces) in enumerate(_folders(path_of).items()):
        await _ask(session, part, f"Who wrote {name}?", _who(source), pieces, position=there + number)


def _who(source: str) -> list[KeptOption]:
    return [KeptOption(label="I did"), KeptOption(label=f"{source[:_NAME]}, or someone else")]


async def _ask(  # noqa: PLR0913 - a row's columns
    session: AsyncSession,
    part: ImportPart,
    title: str,
    options: Sequence[KeptOption],
    pieces: Sequence[UUID],
    *,
    position: int,
) -> None:
    values = {"id": uuid.uuid7(), "user_id": part.user_id, "part_id": part.id, "position": position}
    said = [each.model_dump(mode="json") for each in options]
    new = insert(ImportQuestion).values(**values, title=title, options=said, written_pieces=list(pieces))
    await session.execute(new)


def _folders(path_of: Mapping[UUID, str]) -> dict[str, list[UUID]]:
    """
    By the deepest folders that aren't too many to ask about. Notes that are all in one are asked about one by one.

    Of more than that in one folder, they can only be told apart by all of them: "Some of each" isn't offered.
    """
    parts = {piece_id: path.split("/") for piece_id, path in path_of.items()}
    deepest = max(map(len, parts.values()))
    alone = len({tuple(names[:-1]) for names in parts.values()}) == 1
    found = dict[str, list[UUID]]()
    for depth in [deepest] if alone else range(deepest - 1, 0, -1):
        groups = defaultdict[str, list[UUID]](list)
        for piece_id, names in parts.items():
            groups[_named(names, depth)].append(piece_id)
        if len(groups) <= _MOST_FOLDERS:
            found = groups
            break
    return dict(found) or {"all of these": list(path_of)}


def _named(names: Sequence[str], depth: int) -> str:
    folder = names[: min(depth, len(names) - 1)] if depth < len(names) else names
    if not folder:
        return "the notes in no folder"
    said = "/".join(folder)
    return f'"{said if len(said) <= _NAME else f"…{said[1 - _NAME :]}"}"'


async def written_by_you(session: AsyncSession, part_id: UUID) -> set[UUID]:
    """The pieces you said you wrote."""
    asked = [each for each in await questions_of(session, part_id) if each.written_pieces is not None]
    return {piece_id for each in asked if each.answer == _YOURS for piece_id in each.written_pieces or ()}
