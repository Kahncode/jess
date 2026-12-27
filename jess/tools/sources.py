"""
The tools on the files the user added (features §5b, tech §2.9): find a passage by its words, and read around it.

All of it is someone else's words, so either taints the run, and each passage is recorded as read (`run_sources`).
"""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.sources.search import search_sources
from jess.commands.sources.views import (
    Position,
    SourceFile,
    SourcePassage,
    SourceState,
    as_file,
    as_passage,
    get_source,
    passages_from,
)
from jess.outside.sources import Whose, declare
from jess.tools.registry import Call, Result, tool

_PASSAGES_READ = 10


class SearchWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    words: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    limit: Annotated[int, Field(ge=1, le=20)] = 8


class SourcesFound(BaseModel):
    passages: list[SourcePassage]
    # Those whose name has the words: `state` says whether they could be read
    files: list[SourceFile]


class ReadWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: UUID
    # The position of the first passage to read, as a search gives it
    from_position: Position = 0


class SourceRead(BaseModel):
    file: SourceFile
    passages: list[SourcePassage]
    # Where to go on reading; null: that was the end
    next_position: int | None


declare(SourceFile, Whose.ROW, "media_type", "link")
declare(SourcePassage, Whose.ROW, "link")


@tool(
    "search_sources",
    "Search the files the user added, such as documents, photos of papers, saved emails and recordings, by words they"
    " hold, in any language. Answers with passages: give the user the link of the one you rely on, and read around it"
    " with read_source when it isn't enough.",
    SearchWanted,
    answers=SourcesFound,
)
async def search(call: Call, wanted: SearchWanted) -> Result:
    async with call.transaction() as session:
        found = await search_sources(session, wanted.words, wanted.limit)
    return Result(f"Found {len(found.passages)}", SourcesFound(passages=found.passages, files=found.files))


@tool(
    "read_source",
    "Read a file the user added, some passages at a time, from a position a search gave or from its start.",
    ReadWanted,
    answers=SourceRead,
)
async def read(call: Call, wanted: ReadWanted) -> Result:
    async with call.transaction() as session:
        source = await get_source(session, wanted.source_id)
        rows, following = [], None
        # Until it is checked for orders, nothing of it is shown
        if source.state == SourceState.READY:
            rows, following = await passages_from(session, source.id, wanted.from_position, _PASSAGES_READ)
    passages = [as_passage(source.name, each) for each in rows]
    return Result("Read a file", SourceRead(file=as_file(source), passages=passages, next_position=following))
