"""
The run that tidies one group of pages (tech §6.2, D172): one typed call of a model, with no tool, then code acts on it.

What it applies is one change set, so one Undo brings all of it back. The commands refuse what isn't Jess's to change,
and the rest goes on. A question about two facts waits on their page, apart from it.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.brain.choosing import AskWhich
from jess.commands.brain.loaded import Pages, pages_now
from jess.commands.brain.recorded import brain_files, in_files, settle
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import Actor, Command, CommandError, execute
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.tidying.commands import MendLink, MergePages
from jess.commands.tidying.looking import Look, changed_since, digests, look, note_looked_at
from jess.commands.tidying.reading import Given, Tidied, give
from jess.db.user import require_user
from jess.settings import get_settings

NAME = "brain.tidy"
_COMMANDS = frozenset({MergePages.command, MendLink.command, AskWhich.command})


@dataclass
class _Did:
    # The digest of each page as this run read it, or as its own commands left it since
    seen: dict[str, str]
    merged: int = 0
    mended: int = 0
    asked: int = 0
    # Where each page that became part of another is now
    now_in: dict[str, str] = field(default_factory=dict)

    def at(self, path: str) -> str:
        while path in self.now_in:
            path = self.now_in[path]
        return path

    def __str__(self) -> str:
        return f"Merged {self.merged} pages, mended {self.mended} links, asked about {self.asked} pairs of facts"


@agent_job(name="brain.tidy_run")
async def tidy(held: HeldRun) -> Outcome:
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands

    # What it costs, the checks for orders included, is the routine's, as is its limit
    held.routine = NAME
    asked_for = held.state or {}
    async with held.record.transaction() as session:
        pages = await pages_now(session)
        found = await look(session, pages.content)
        # One already up to date stays so when this run changes a link of it
        seen = digests(pages.content)
        current = seen.keys() - await changed_since(session, seen)
    paths = [path for path in asked_for.get("pages", []) if path in found.pages]
    if not paths:
        return Outcome(result=RunResult.SILENT, output="Its pages are gone")
    try:
        given, answer = await _read(held, found, pages, paths)
    except (ModelCallError, CommandError) as error:
        why = str(error) if isinstance(error, CommandError) else "The model gave no answer"
        return Outcome(result=RunResult.FAILED, output=f"{why}. These pages wait for next week")
    if held.unchecked:
        output = "Some words couldn't be checked for orders to me: these pages wait for next week"
        return Outcome(result=RunResult.FAILED, output=output)
    did = await _act(held, found, given, answer, _Did(seen))
    async with held.work().transaction() as session:
        now = digests((await pages_now(session)).content)
        # One that someone else changed meanwhile was read by nobody as it is now
        looked_at = {path for path in {*current, *asked_for.get("settles", [])} if path in now}
        await note_looked_at(session, {path: now[path] for path in looked_at if now[path] == did.seen.get(path)})
    changed = did.merged or did.mended or did.asked
    return Outcome(result=RunResult.PROGRESS if changed else RunResult.SILENT, output=str(did))


async def _read(held: HeldRun, found: Look, pages: Pages, paths: Sequence[str]) -> tuple[Given, Tidied]:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415
    from jess.tools.loaded import Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    async with held.record.transaction() as session:
        await record_sources(session, held.id, Loaded(pages={path: pages.loaded(path) for path in paths}))
        name, user_id = await assistant_name(session, get_settings().data.root), await require_user(session)
    given = await give(Gate(held), found, pages, paths)
    if held.unchecked:
        return given, Tidied()
    purpose = Purpose(Role.CLASSIFIER, routine=NAME, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    return given, await structured(model, prompt("tidy-brain", name), given.text, Tidied, given.problem)


async def _act(held: HeldRun, found: Look, given: Given, answer: Tidied, did: _Did) -> _Did:
    pairs = [(given.facts[each.fact - 1], given.facts[each.other - 1]) for each in answer.disagree]
    # Before their page may become part of another, which takes the question along
    for (path, one), (other_path, other) in pairs:
        if path == other_path:
            did.asked += await _done(held, did, AskWhich(path=path, one=one.text, other=other.text))
    for each in answer.links:
        link = given.links[each.link - 1]
        did.mended += await _done(held, did, MendLink(path=link.page, link=link.link, to=given.pages[each.page - 1]))
    for each in answer.same:
        await _merge(held, found, did, given.pages[each.page - 1], given.pages[each.other - 1])
    for (path, one), (other_path, other) in pairs:
        if path != other_path and did.at(path) == did.at(other_path):
            did.asked += await _done(held, did, AskWhich(path=did.at(path), one=one.text, other=other.text))
    return did


async def _merge(held: HeldRun, found: Look, did: _Did, one: str, other: str) -> None:
    """Into the page that says more, or into the other when a line of yours links to that one."""
    one, other = did.at(one), did.at(other)
    if one == other or other not in found.twins.get(one, frozenset()):
        return
    into, gone = sorted((one, other), key=lambda path: (-len(found.pages[path]), path))
    for path, left in ((into, gone), (gone, into)):
        if await _done(held, did, MergePages(path=path, gone=left)):
            did.merged += 1
            did.now_in[left] = path
            return


async def _done(held: HeldRun, did: _Did, command: Command[Any]) -> bool:
    """In a transaction of its own: a refusal takes back its files too, and the rest goes on."""
    try:
        async with held.work(_COMMANDS).transaction() as session:
            # The brain is this transaction's from here on, so all that changes is the command's
            await settle(session)
            before = await _content(session)
            done = (await execute(session, command, actor=Actor.JESS)).change_set_id is not None
            after = await _content(session)
    except CommandError:
        return False
    touched = {path for path, content in before.items() if after.get(path) != content}
    # Of one changed by someone else since it was read, the command may have brought words here that nobody read
    if all(did.seen.get(path) == digest for path, digest in digests(before, touched).items()):
        did.seen |= digests(after, touched)
    return done


async def _content(session: AsyncSession) -> Mapping[str, bytes]:
    return await in_files(brain_files(session).pages)
