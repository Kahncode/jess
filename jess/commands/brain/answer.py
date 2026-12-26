"""
An answer read from the brain (features §16): one typed call of a model, given only the pages the search found.

Code checks it: the files it names are among those given, and it is never surer than the weakest fact it rests on,
whatever the model says of it. When it names no fact, nobody is said to have stated it. It has no tools, so what someone else claims in a page can sway its words and nothing else.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from jess.agents.markers import broken_markers
from jess.agents.prompts import prompt
from jess.agents.structured import structured
from jess.ai.client import ModelCalls
from jess.assistant import assistant_name
from jess.commands.brain.known import Confidence, Fact
from jess.commands.brain.loaded import Pages, pages_now
from jess.commands.brain.read import PageName, named
from jess.commands.costs.ledger import Purpose
from jess.commands.keys import find_keys, without_keys
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish, hold, open_run
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.secrets.client import SecretsClient
from jess.db.fencing import RunStoppedError
from jess.db.pause import JessIsUpdatingError
from jess.jobs import Work
from jess.outside.gate import Gate
from jess.outside.markers import cut
from jess.outside.pages import tell_page
from jess.settings import get_settings
from jess.tools.loaded import Loaded, record_sources

# What one answer reads: the best pages found, each cut at this many characters
MOST_PAGES, _PAGE_LENGTH = 8, 12_000


class AnswerView(BaseModel):
    # With its dates, times and amounts as markers (`jess.agents.markers`). None: none of the pages has it
    answer: str | None
    # Those it was read from
    files: list[PageName]
    # Of the weakest fact it rests on, and whose claim that is or what it was worked out from. None without an answer,
    # and when how sure it is isn't known: the model called it stated and named no fact
    confidence: Confidence | None
    source: str | None
    # Something someone else claims there was held back, or couldn't be checked: it wasn't read
    left_out: bool


class _Answered(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: Annotated[str, Field(max_length=2_000)] | None
    files: list[int]
    facts: list[int]
    known: Confidence


@dataclass(frozen=True)
class _Given:
    text: str
    # By number, from 1
    files: list[str]
    facts: list[tuple[int, Fact]]
    left_out: bool

    def problem(self, found: _Answered) -> str | None:
        if found.answer is None:
            return None
        if not found.answer.strip() or not found.files:
            return "Name the files the answer is in. When none has it, `answer` is null"
        wrong = [f"there is no file {n}" for n in found.files if not 1 <= n <= len(self.files)]
        wrong += [f"there is no fact F{n}" for n in found.facts if not 1 <= n <= len(self.facts)]
        wrong += [f"this can't be read: {each}" for each in broken_markers(found.answer)]
        return "; ".join(wrong[:10]) or None

    def view(self, found: _Answered) -> AnswerView:
        if found.answer is None:
            return AnswerView(answer=None, files=[], confidence=None, source=None, left_out=self.left_out)
        rests_on = [self.facts[number - 1] for number in found.facts]
        files = dict.fromkeys([*found.files, *(number for number, _ in rests_on)])
        weakest = min((fact.known for _, fact in rests_on), key=lambda known: known.confidence.strength, default=None)
        confidence: Confidence | None
        if weakest is None:
            # Only a fact shows that you said it. The model's word counts when it is weaker
            confidence, source = None if found.known is Confidence.STATED else found.known, None
        elif found.known.strength < weakest.confidence.strength:
            confidence, source = found.known, None
        else:
            confidence, source = weakest.confidence, weakest.source
        return AnswerView(
            answer=found.answer.strip(),
            files=[named(self.files[number - 1]) for number in files],
            confidence=confidence,
            source=source,
            left_out=self.left_out,
        )


async def answer_from(work: Work, client: SecretsClient, paths: Sequence[str], question: str) -> AnswerView:
    """What the pages say of it. Raises a `ModelCallError` when no model answered, a limit reached included."""
    async with work.transaction() as session:
        pages = await pages_now(session)
    # Those still there
    read = [path for path in paths[:MOST_PAGES] if path in pages.content]
    if not read:
        return AnswerView(answer=None, files=[], confidence=None, source=None, left_out=False)
    loaded = Loaded(pages={path: pages.loaded(path) for path in read})
    async with work.transaction() as session:
        run_id = await open_run(session, NewRun(RunKind.MODEL, "background"))
        await record_sources(session, run_id, loaded)
    async with hold(work, client, run_id) as held:
        try:
            view = await _ask(held, pages, read, question)
        except RunStoppedError, JessIsUpdatingError:
            raise
        except Exception as error:
            why = str(error) if isinstance(error, CommandError) else type(error).__name__
            await finish(held, Outcome(result=RunResult.FAILED, output=why))
            raise
        # Without the question or the answer: they are private
        await finish(held, Outcome(result=RunResult.SILENT, output=f"Answered from {len(view.files)} pages"))
    return view


async def _ask(held: HeldRun, pages: Pages, read: list[str], question: str) -> AnswerView:
    given = await _give(Gate(held), pages, read)
    async with held.record.transaction() as session:
        name = await assistant_name(session, get_settings().data.root)
    text = f"Question:\n{without_keys(question, find_keys(question))}\n\n{given.text}"
    model = await ModelCalls(held.record.database, held.client).model(_user(held), Purpose(Role.CHAT, run_id=held.id))
    return given.view(await structured(model, prompt("answer", name), text, _Answered, given.problem))


async def _give(gate: Gate, pages: Pages, read: list[str]) -> _Given:
    facts: list[tuple[int, Fact]] = []
    said: list[str] = []
    left_out = False
    for number, path in enumerate(read, start=1):

        def label(fact: Fact, number: int = number) -> str:
            facts.append((number, fact))
            return f"[F{len(facts)}] "

        told = await tell_page(gate, pages, path, label)
        left_out |= told.left_out
        said.append(f"File {number}, {told.path}:\n{cut(told.text, _PAGE_LENGTH)}")
    return _Given("\n\n".join(said), read, facts, left_out)


def _user(held: HeldRun) -> UUID:
    assert held.record.user_id is not None  # noqa: S101 - a run is someone's
    return held.record.user_id
