"""
The run that reads a source (tech §1.3, §2.9): its file to text, in passages, checked for orders before it can be found.

- A document is parsed in a process of its own (`jess.parsing`). A picture, or a scanned page, goes to the model for
  pictures; a recording, to the one for speech, piece by piece. Any other kind, to a script of the library that Jess
  writes for it (`jess.commands.readers`). What a model wrote down is stored as it comes, so a try that was cut short is
  paid for once.
- Its text is then checked for orders to Jess. One that seems to give some has one card, and its passages stay held
  back until you answer it.

It has no tools and runs no command: all it can do is write the source's own text. A reader is written by a run of its
own, which is told nothing of what the file says.
"""

import asyncio
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ARRAY, Text, cast, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.captures.files import MAX_PICTURE_BYTES, reader_of
from jess.commands.captures.sound import UnreadableRecordingError, pieces
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.going_through.starting import go_through
from jess.commands.injection.checked import Verdict
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role, model_for
from jess.commands.readers.kinds import kind_of
from jess.commands.readers.reading import UnknownFile, read_unknown
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.sources.files import SourceFiles
from jess.commands.sources.passages import passages
from jess.commands.sources.queueing import LOST, TO_READ, CantReadError, Failure, cant_read
from jess.commands.sources.views import SourceKind, SourceState
from jess.db.fencing import RunStoppedError
from jess.db.model_models import ModelPrice
from jess.db.pause import JessIsUpdatingError
from jess.db.source_models import SourceRow, SourceSegment
from jess.db.user import require_user
from jess.parsing import Parsed, ParseError, parse
from jess.settings import get_settings
from shared.core.logging import get_logger

_BLIND = Failure("no_vision", "The model I use for pictures can't see them: pick another in Settings, Tools and models")
_TOO_LARGE = Failure("too_large", "This picture is too large for me to read", again=False)
_NO_SOUND = Failure("unreadable_recording", "I can't read this recording", again=False)
_EMPTY = Failure("nothing_in_it", "I found no words in this file", again=False)
_UNKNOWN = Failure("unknown_kind", "I couldn't work out how to read this kind of file. I keep it as it is", again=False)
_UNCHECKED = Failure("unchecked", "I couldn't check this file for orders to me, so I don't use it yet")
_UNEXPECTED = Failure("unexpected", "Something went wrong on my side")
# Checked together: a failure loses no more than this, and a source that gives orders has few cards
_CHECKED_AT_ONCE = 200_000
_FORGOTTEN = {"failure": None, "why": None, "next_try_at": None}


class _Written(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(max_length=50_000)]


@dataclass(frozen=True)
class _Shown:
    media_type: str
    content: bytes


@dataclass(frozen=True)
class _Taken:
    id: UUID
    user: UUID
    source: SourceRow
    assistant: str
    sees: bool

    @property
    def found_in(self) -> FoundIn:
        return FoundIn(place="source", id=self.id, name=self.source.name)


@agent_job(name="sources.read_run")
async def read_file(held: HeldRun) -> Outcome:
    try:
        return await _read(held)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except CantReadError as error:
        failure = error.failure
    except FileNotFoundError:
        failure = LOST
    except ParseError as error:
        failure = Failure(error.code, str(error), again=False)
    except CommandError as error:
        failure = Failure(error.code, str(error))
    except Exception:  # noqa: BLE001 - whatever stops it, the source says so and is tried again
        get_logger().exception("A file could not be read", run=str(held.id))
        failure = _UNEXPECTED
    async with held.record.transaction() as session:
        if (source := await _mine(session, held)) is not None:
            await cant_read(session, source.id, failure)
    return Outcome(result=RunResult.FAILED, output=failure.why)


async def _mine(session: AsyncSession, held: HeldRun, *, lock: bool = False) -> SourceRow | None:
    """The source this run reads, unless it was deleted, or another run took it over."""
    query = select(SourceRow).where(SourceRow.run_id == held.id, SourceRow.state.in_(TO_READ))
    query = query.execution_options(populate_existing=True)
    return (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()


async def _read(held: HeldRun) -> Outcome:
    async with held.work().transaction() as session:
        if (source := await _mine(session, held)) is None:
            return Outcome(result=RunResult.SILENT, output="It isn't to read any more")
        model = await model_for(session, Role.VISION)
        sees = (await session.execute(select(ModelPrice.sees).where(ModelPrice.model == model))).scalar_one_or_none()
        name = await assistant_name(session, get_settings().data.root)
        taken = _Taken(source.id, await require_user(session), source, name, sees is not False)
    if source.state != SourceState.TO_CHECK:
        media_type, parts = await _parts(held, taken)
        if parts is None:
            await _unreadable(held, media_type)
            return Outcome(result=RunResult.SILENT, output="A kind of file I can't read")
        await _store(held, taken, media_type, parts)
    await _check(held, taken)
    return Outcome(result=RunResult.SILENT, output="Read a file")


async def _parts(held: HeldRun, taken: _Taken) -> tuple[str, list[tuple[str, str]] | None]:
    """What it is, and its text by parts; None for a kind no reader could be written for."""
    source = taken.source
    path = SourceFiles.configured().path(source.sha256 or "")
    if source.kind == SourceKind.RECORDING:
        return source.media_type, await _heard(held, taken, reader_of(source.media_type) or "")
    if source.kind == SourceKind.PHOTO:
        if source.size_bytes > MAX_PICTURE_BYTES:
            raise CantReadError(_TOO_LARGE)
        picture = _Shown(source.media_type, await asyncio.to_thread(path.read_bytes))
        return source.media_type, [("", (await _seen(held, taken, [picture]))[0])]
    parsed = await parse(path)
    if not parsed.readable:
        return parsed.media_type, await read_unknown(held, await _unknown(source, path, parsed))
    seen = iter(
        await _seen(
            held,
            taken,
            [_Shown(each.picture.media_type, each.picture.content) for each in parsed.parts if each.picture],
        )
    )
    return parsed.media_type, [(each.label, each.text if each.picture is None else next(seen)) for each in parsed.parts]


async def _unknown(source: SourceRow, path: Path, parsed: Parsed) -> UnknownFile:
    if parsed.shape is None:
        raise CantReadError(_UNEXPECTED)
    content = await asyncio.to_thread(path.read_bytes)
    kind = kind_of(parsed.media_type, parsed.shape.start, source.name)
    return UnknownFile(content, kind, parsed.shape, source.space_id)


async def _seen(held: HeldRun, taken: _Taken, pictures: list[_Shown]) -> list[str]:
    """What each says, by the model for pictures: those written down by an earlier try aren't sent again."""
    from pydantic_ai.messages import BinaryContent  # noqa: PLC0415 - `jess.ai` and the agents use the commands

    from jess.agents.prompts import prompt  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.reader import Material, read_outside  # noqa: PLC0415

    heard = list(taken.source.heard)
    if len(heard) >= len(pictures):
        return heard
    if not taken.sees:
        raise CantReadError(_BLIND)
    purpose = Purpose(Role.VISION, space_id=taken.source.space_id, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(taken.user, purpose)
    instructions = prompt("read-picture", taken.assistant)
    for picture in pictures[len(heard) :]:
        shown = BinaryContent(picture.content, media_type=picture.media_type)
        material = Material(taken.found_in, "The picture", shown)
        written = await read_outside(held, model, instructions, material, _Written, beside="Write down this picture.")
        heard.append(await _keep(held, len(heard), written.text))
    return heard


async def _heard(held: HeldRun, taken: _Taken, reader: str) -> list[tuple[str, str]]:
    from jess.ai.speech import Piece, SpeechCalls  # noqa: PLC0415 - `jess.ai` uses the commands

    heard = list(taken.source.heard)
    calls = SpeechCalls(held.record.database, held.client)
    purpose = Purpose(Role.SPEECH_TO_TEXT, space_id=taken.source.space_id, run_id=held.id)
    sound, number = pieces(SourceFiles.configured().path(taken.source.sha256 or ""), reader), 0
    try:
        while (piece := await asyncio.to_thread(next, sound, None)) is not None:
            if number >= len(heard):
                heard.append(await _keep(held, number, await calls.transcribe(taken.user, purpose, Piece(*piece))))
            number += 1
    except UnreadableRecordingError:
        raise CantReadError(_NO_SOUND) from None
    finally:
        await asyncio.to_thread(sound.close)
    return [("", " ".join(each for each in heard if each))]


async def _keep(held: HeldRun, number: int, said: str) -> str:
    """Store what a model wrote down, unless the source is no longer this run's."""
    said = said.replace("\0", "").strip()
    async with held.work().transaction() as session:
        mine = (SourceRow.run_id == held.id) & (func.cardinality(SourceRow.heard) == number)
        kept = func.array_append(SourceRow.heard, cast(said, Text), type_=ARRAY(Text))
        if (await session.execute(update(SourceRow).where(mine).values(heard=kept).returning(SourceRow.id))).first():
            return said
    raise RunStoppedError


async def _store(held: HeldRun, taken: _Taken, media_type: str, parts: list[tuple[str, str]]) -> None:
    if not (found := passages(parts)):
        raise CantReadError(_EMPTY)
    async with held.work().transaction() as session:
        if await _mine(session, held, lock=True) is None:
            raise RunStoppedError
        await session.execute(delete(SourceSegment).where(SourceSegment.source_id == taken.id))
        shared = {"user_id": taken.user, "source_id": taken.id}
        rows = [
            shared | {"position": at, "label": each.label, "start": each.start, "end": each.end, "text": each.text}
            for at, each in enumerate(found)
        ]
        await session.execute(insert(SourceSegment), [{"id": uuid.uuid7(), **row} for row in rows])
        done = {"state": SourceState.TO_CHECK, "media_type": media_type, "heard": [], "tries": 0}
        await session.execute(update(SourceRow).where(SourceRow.id == taken.id).values(**done, **_FORGOTTEN))


async def _unreadable(held: HeldRun, media_type: str) -> None:
    async with held.work().transaction() as session:
        if (source := await _mine(session, held, lock=True)) is None:
            raise RunStoppedError
        kept = {"failure": _UNKNOWN.code, "why": _UNKNOWN.why, "next_try_at": None, "media_type": media_type}
        values = update(SourceRow).where(SourceRow.id == source.id).values(state=SourceState.UNREADABLE, **kept)
        await session.execute(values)


async def _check(held: HeldRun, taken: _Taken) -> None:
    """Look for orders in all that a tool will quote of it, exactly as it will: it is then never checked again."""
    from jess.outside.gate import Gate  # noqa: PLC0415 - `jess.ai` and the agents use the commands

    query = select(SourceSegment.label, SourceSegment.text).where(SourceSegment.source_id == taken.id)
    async with held.record.transaction() as session:
        rows = (await session.execute(query.order_by(SourceSegment.position))).all()
    batches: list[list[str]] = [list(dict.fromkeys([taken.source.name, *(each.label for each in rows if each.label)]))]
    for each in rows:
        if sum(map(len, batches[-1])) + len(each.text) > _CHECKED_AT_ONCE:
            batches.append([])
        batches[-1].append(each.text)
    gate = Gate(held)
    for texts in batches:
        if (await gate.verdicts({taken.found_in: texts}))[taken.found_in] is Verdict.UNCHECKED:
            raise CantReadError(Failure(gate.stopped.code, str(gate.stopped)) if gate.stopped else _UNCHECKED)
    async with held.work().transaction() as session:
        if await _mine(session, held, lock=True) is None:
            raise RunStoppedError
        ready = update(SourceRow).where(SourceRow.id == taken.id).values(state=SourceState.READY, tries=0, **_FORGOTTEN)
        await session.execute(ready)
        # A document is gone through once, by itself
        await go_through(session, taken.id)
