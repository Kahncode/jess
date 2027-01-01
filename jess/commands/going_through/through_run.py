"""
The run that goes through a source (tech §1.3, §2.9): the reader, tainted, with no tools and no grant.

A document is read from its passages; a thread, and a meeting's notes that are only linked, live from where their text
stays. The answers of the three
steps only choose among what code gave them; what comes of it is one command, which proposes and adds nothing but what
you allowed. A passage that seems to give Jess orders is left out: it has a card of its own.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.agreement.texts import how_to_work
from jess.commands.brain.core import core_facts
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.decisions.thread import ThreadRead
from jess.commands.going_through.cutting import Cut, Passage, chunks, cut, digest_of, numbered
from jess.commands.going_through.meeting_text import NOTES, read_notes
from jess.commands.going_through.parts import with_files
from jess.commands.going_through.proposing import ProposeTopics
from jess.commands.going_through.starting import cant_go_through, name_thread, note_label
from jess.commands.going_through.topics import STEPS, Reader
from jess.commands.injection.checked import Verdict, verdicts
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.mail.opening import open_mail
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.sources.passages import passages
from jess.commands.sources.queueing import Failure
from jess.commands.sources.views import SourceKind
from jess.db.fencing import RunStoppedError
from jess.db.pause import JessIsUpdatingError
from jess.db.source_models import SourceReview, SourceRow, SourceSegment
from jess.db.user import require_user
from jess.providers.problems import ProviderError
from jess.settings import get_settings
from shared.core.logging import get_logger
from shared.mail_contract import MailLabel

# In characters: the longest source gone through
_LONGEST = 400_000
_TOO_LONG = Failure("too_long", "This is too long for me to go through. Ask me about a part of it", again=False)
_HELD = Failure("held_back", "This seems to give me orders. I took nothing from it", again=False)
_GONE = Failure("gone", "These emails aren't in the mailbox any more", again=False)
_NO_NOTES = Failure("no_notes", "There is nothing in these notes", again=False)
_UNCHECKED = Failure("unchecked", "I couldn't check this for orders to me, so I haven't gone through it")
_MAILBOX = Failure("mailbox", "The mailbox isn't answering now")
_UNEXPECTED = Failure("unexpected", "Something went wrong on my side")


class _FailedError(Exception):
    def __init__(self, failure: Failure) -> None:
        super().__init__(failure.code)
        self.failure = failure


@dataclass(frozen=True)
class _Taken:
    passages: list[Passage]
    # Of a thread: all of its emails, gone through once this ends
    emails: tuple[str, ...] = ()
    # That thread as it is now; None: it is a document, or wasn't gone through
    read: ThreadRead | None = None


@agent_job(name="sources.go_run")
async def go_through_source(held: HeldRun) -> Outcome:
    try:
        return await _go(held)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except _FailedError as error:
        failure = error.failure
    except ProviderError:
        failure = _MAILBOX
    except CommandError as error:
        failure = Failure(error.code, str(error))
    except Exception:  # noqa: BLE001 - whatever stops it, the source says so and is tried again
        get_logger().exception("A source could not be gone through", run=str(held.id))
        failure = _UNEXPECTED
    async with held.record.transaction() as session:
        if (source := await _mine(session, held)) is not None:
            await cant_go_through(session, source.id, failure)
    return Outcome(result=RunResult.FAILED, output=failure.why)


async def _mine(session: AsyncSession, held: HeldRun) -> SourceRow | None:
    """The source this run goes through, unless it was deleted, or another run took it over."""
    query = select(SourceRow).join(SourceReview, SourceReview.source_id == SourceRow.id)
    query = query.where(SourceReview.run_id == held.id, SourceReview.state != "done")
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()


async def _go(held: HeldRun) -> Outcome:
    async with held.record.transaction() as session:
        if (source := await _mine(session, held)) is None:
            return Outcome(result=RunResult.SILENT, output="It isn't to go through any more")
    linked = source.storage == "reference"
    read = (_thread if source.kind == SourceKind.THREAD else _notes) if linked else _document
    taken = await read(held, source)
    if sum(len(each.text) for each in taken.passages) > _LONGEST:
        raise _FailedError(_TOO_LONG)
    clear, all_of_it = await _clear(held, source, taken.passages), Cut()
    if clear:
        reader = await _reader(held, source)
        for some in chunks(clear):
            found = cut(source, some, *await reader.topics(numbered(some)))
            all_of_it.segments += found.segments
            all_of_it.readings += found.readings
            all_of_it.texts += found.texts
    if not linked:
        # Its other passages stay as they are
        all_of_it.segments += [each.whole() for each in taken.passages if each not in clear]
        all_of_it.segments.sort(key=lambda each: each.start)
    # As the tools will quote them, so that finding one costs no call
    await _check(held, source, all_of_it.texts)
    return await _propose(held, source, all_of_it, taken)


async def _propose(held: HeldRun, source: SourceRow, found: Cut, taken: _Taken) -> Outcome:
    command = ProposeTopics(
        source_id=source.id,
        segments=tuple(found.segments),
        readings=tuple(found.readings),
        emails=taken.emails,
        read=taken.read,
    )
    async with held.work(frozenset({command.command})).transaction() as session:
        if await _mine(session, held) is None:
            raise RunStoppedError
        done = await execute(session, command, actor=Actor.JESS)
    result = RunResult.DELIVER if found.readings else RunResult.SILENT
    return Outcome(result=result, output=done.summary or "Nothing in it")


async def _document(held: HeldRun, source: SourceRow) -> _Taken:
    query = select(SourceSegment).where(SourceSegment.source_id == source.id).order_by(SourceSegment.position)
    async with held.record.transaction() as session:
        rows = (await session.execute(query)).scalars().all()
    return _Taken([Passage(each.label, each.start, each.end, each.text, id=each.id) for each in rows])


async def _thread(held: HeldRun, source: SourceRow) -> _Taken:
    """Live, and only the emails it has since the last time. Its text goes to no table."""
    assert source.connection_id is not None  # noqa: S101 - a constraint
    async with held.record.transaction() as session:
        query = select(SourceReview.emails, SourceReview.labelled).where(SourceReview.source_id == source.id)
        before, labelled = (await session.execute(query)).one()
        mail = await open_mail(session, held.client, source.connection_id)
    if (thread := await mail.read_thread(source.external_id or "")) is None:
        raise _FailedError(_GONE)
    has_label = MailLabel.TASK in thread.labels
    async with held.work().transaction() as session:
        await note_label(session, source.id, labelled=has_label)
        if not source.name:
            # Older than the emails Jess keeps
            await name_thread(session, source.id, thread.emails[0].headers.subject)
    if labelled and not has_label:
        # You took it off meanwhile, and nothing else asked
        return _Taken([], tuple(before))
    ids = [each.headers.ref.external_id for each in thread.emails]
    parts = await with_files(mail, thread, only=[each for each in ids if each not in before])
    passages = [
        Passage(each.label, each.start, each.end, each.text, part=part.id) for part in parts for each in part.passages
    ]
    dates = [each.headers.at for each in thread.emails]
    read = ThreadRead(emails=len(dates), first_at=min(dates), last_at=max(dates))
    return _Taken(passages, tuple(dict.fromkeys([*before, *ids])), read)


async def _notes(held: HeldRun, source: SourceRow) -> _Taken:
    """A meeting's, only linked: live too, and only when they changed since the last time."""
    if not (text := await read_notes(held, source)).strip():
        raise _FailedError(_NO_NOTES)
    async with held.record.transaction() as session:
        query = select(SourceReview.emails).where(SourceReview.source_id == source.id)
        before = (await session.execute(query)).scalar_one()
    if (digest := digest_of(text)) in before:
        return _Taken([], tuple(before))
    found = passages([("", text)])
    return _Taken([Passage(each.label, each.start, each.end, each.text, part=NOTES) for each in found], (digest,))


def _found_in(source: SourceRow) -> FoundIn:
    return FoundIn(place="source", id=source.id, name=source.name)


async def _check(held: HeldRun, source: SourceRow, texts: Collection[str]) -> dict[str, Verdict]:
    from jess.outside.gate import Gate  # noqa: PLC0415 - `jess.ai` and the agents use the commands

    if not texts:
        return {}
    gate = Gate(held)
    if (await gate.verdicts({_found_in(source): list(texts)}))[_found_in(source)] is Verdict.UNCHECKED:
        raise _FailedError(Failure(gate.stopped.code, str(gate.stopped)) if gate.stopped else _UNCHECKED)
    async with held.record.transaction() as session:
        return await verdicts(session, set(texts))


async def _clear(held: HeldRun, source: SourceRow, passages: Sequence[Passage]) -> list[Passage]:
    """Those that give Jess no orders. No model but the classifier reads another, which has a card."""
    known = await _check(held, source, [each.text for each in passages])
    clear = [each for each in passages if known[each.text] is Verdict.CLEAR]
    if passages and not clear:
        raise _FailedError(_HELD)
    return clear


async def _reader(held: HeldRun, source: SourceRow) -> Reader:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.tools.loaded import CORE_LOADED, Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    async with held.record.transaction() as session:
        core, name = await core_facts(session), await assistant_name(session, get_settings().data.root)
        loaded = Loaded(untrusted=True)
        loaded.pages |= CORE_LOADED if core else {}
        await record_sources(session, held.id, loaded)
        told = [each for each in (await how_to_work(session, source.space_id), core) if each]
        user_id = await require_user(session)
    purpose = Purpose(Role.CLASSIFIER, space_id=source.space_id, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    prompts = {each: "\n\n".join([prompt(each, name), *told]) for each in STEPS}
    return Reader(held, model, prompts, _found_in(source))
