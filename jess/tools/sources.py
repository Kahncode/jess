"""
The tools on the user's files and emails (features §5b, tech §2.9): find a passage, read around it, go through it all.

A thread is read in its mailbox each time: its text isn't kept.

All of it is someone else's words, so either taints the run, and each passage is recorded as read (`run_sources`).
"""

from collections.abc import Sequence
from itertools import zip_longest
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from jess.commands.effects.emails import ThreadRef
from jess.commands.going_through.live import Quoted, ThreadPassage, read_live, search_live
from jess.commands.going_through.meeting_text import NotesPassage, read_linked
from jess.commands.going_through.starting import ThreadNotFoundError, go_through, go_through_thread
from jess.commands.sources.search import search_sources
from jess.commands.sources.views import (
    Position,
    SourceFile,
    SourceKind,
    SourcePassage,
    SourceState,
    as_file,
    as_passage,
    get_source,
    passages_from,
)
from jess.db.mail_models import EmailRow
from jess.outside.sources import Whose, declare
from jess.tools.registry import CHAT_ONLY, Call, Result, tool

_PASSAGES_READ = 10


class SearchWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    words: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    limit: Annotated[int, Field(ge=1, le=20)] = 8


class SourcesFound(BaseModel):
    passages: list[Quoted]
    # Those whose name has the words: `state` says whether they could be read
    files: list[SourceFile]
    # Mailboxes that didn't answer, so their emails may say more
    mailboxes_unanswered: int = 0


class ReadWanted(BaseModel):
    """One of the two, as a search gives it."""

    model_config = ConfigDict(extra="forbid")
    source_id: UUID | None = None
    thread: ThreadRef | None = None
    # The position of the first passage to read, as a search gives it
    from_position: Position = 0

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.source_id is None) == (self.thread is None):
            error = "Give source_id or thread"
            raise ValueError(error)
        return self


class SourceRead(BaseModel):
    # None for emails
    file: SourceFile | None
    passages: list[Quoted | NotesPassage]
    # Where to go on reading; null: that was the end
    next_position: int | None


class GoThroughWanted(BaseModel):
    """One of the three."""

    model_config = ConfigDict(extra="forbid")
    source_id: UUID | None = None
    thread: ThreadRef | None = None
    # An email of the thread, as mail_find gives it
    email_id: UUID | None = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if sum(each is not None for each in (self.source_id, self.thread, self.email_id)) != 1:
            error = "Give one of source_id, thread and email_id"
            raise ValueError(error)
        return self


class GoingThrough(BaseModel):
    # False: it is under way, or it is a file gone through already
    started: bool


declare(SourceFile, Whose.ROW, "media_type", "link")
declare(SourcePassage, Whose.ROW, "link")
declare(ThreadPassage, Whose.ROW, "link")
declare(NotesPassage, Whose.ROW)
declare(GoingThrough, Whose.YOURS)


@tool(
    "search_sources",
    "Search what the user was sent or added, by words it holds, in any language: their files, such as documents, photos"
    " of papers and recordings, and their emails. Answers with passages: give the user the link of the one you rely on,"
    " and read around it with read_source when it isn't enough.",
    SearchWanted,
    answers=SourcesFound,
)
async def search(call: Call, wanted: SearchWanted) -> Result:
    async with call.transaction() as session:
        found = await search_sources(session, wanted.words, wanted.limit)
    live, unanswered = await search_live(call.held, wanted.words, wanted.limit)
    # What the mailbox gives now is more than the excerpt kept
    known = {each.passage_id for each in live if isinstance(each, SourcePassage)}
    kept = [each for each in found.passages if each.passage_id not in known]
    # Neither pushes the other out
    passages = [each for pair in zip_longest(kept, live) for each in pair if each is not None][: wanted.limit]
    content = SourcesFound(passages=passages, files=found.files, mailboxes_unanswered=unanswered)
    return Result(f"Found {len(passages)}", content)


@tool(
    "read_source",
    "Read a file the user added or the notes of a meeting (`source_id`), or a thread of emails with its attachments"
    " (`thread`), some passages at a time, from a position a search gave or from the start.",
    ReadWanted,
    answers=SourceRead,
)
async def read(call: Call, wanted: ReadWanted) -> Result:
    thread, file, position = wanted.thread, None, wanted.from_position
    passages: Sequence[Quoted | NotesPassage] = []
    following, linked = None, None
    if wanted.source_id is not None:
        async with call.transaction() as session:
            source = await get_source(session, wanted.source_id)
            if source.kind == SourceKind.MEETING and source.linked:
                linked = source
                file = as_file(source)
            elif source.connection_id is not None and source.external_id is not None:
                thread = ThreadRef(connection_id=source.connection_id, thread_id=source.external_id)
            else:
                file = as_file(source)
                # Until it is checked for orders, nothing of it is shown
                if source.state == SourceState.READY:
                    rows, following = await passages_from(session, source.id, position, _PASSAGES_READ)
                    passages = [as_passage(source.name, each) for each in rows]
    if linked is not None:
        passages, following = await read_linked(call.held, linked, position, _PASSAGES_READ)
    if thread is not None:
        passages, following = await read_live(call.held, thread, position, _PASSAGES_READ)
    said = "Read a file" if thread is None else "Read emails"
    return Result(said, SourceRead(file=file, passages=list(passages), next_position=following))


@tool(
    "sources_go_through",
    "Go through a whole file or thread of emails that is about several things, when the user asks to sort it out, or to"
    " take what is in it into their tasks. It runs by itself, and everything found comes on one card for the user to"
    " keep or skip: say so, and don't add any of it yourself.",
    GoThroughWanted,
    answers=GoingThrough,
    given_to=CHAT_ONLY,
)
async def start(call: Call, wanted: GoThroughWanted) -> Result:
    async with call.transaction() as session:
        thread = wanted.thread
        if wanted.email_id is not None:
            if (email := await session.get(EmailRow, wanted.email_id)) is None:
                raise ThreadNotFoundError
            thread = ThreadRef(connection_id=email.connection_id, thread_id=email.thread_id)
        if thread is not None:
            _, started = await go_through_thread(session, thread)
        else:
            assert wanted.source_id is not None  # noqa: S101 - one of the three is there
            started = await go_through(session, wanted.source_id)
    return Result(
        "Started going through it" if started else "It was gone through already", GoingThrough(started=started)
    )
