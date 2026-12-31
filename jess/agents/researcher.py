"""
The researcher (tech §1.3, §5.4): a sub-run that searches and reads the web for one question, and reports what it found.

It has a way out and reads what anyone wrote, so it has nothing of yours but that question. An address in the question
is one it may open only when nobody but you, or a page read before, can have put it there: a run that read an email may
have been told to write one, with your words in it.
"""

from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlsplit

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.agents.prompts import prompt
from jess.agents.sub_runs import SubTask, in_sub_run
from jess.commands.home_route.suggesting import Refused, suggest_home_route
from jess.commands.injection.origins import outside_items
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun, RunKind
from jess.commands.runs.on_the_web import OnTheWeb
from jess.db.chat_models import Message
from jess.db.item_models import Item
from jess.db.run_models import ToolCall
from jess.db.time_models import Run
from jess.tools.grants import grants_for
from jess.web.addresses import OutsideRulesError, addresses_in, checked, same
from jess.web.report import Findings, Report, report_of

_NOT_YOURS = "It came from something someone else wrote: only the user can have it opened, by writing it here"


async def on_the_web(held: HeldRun, question: str) -> OnTheWeb:
    """What a researcher of this question starts with: the addresses in it that it may open."""
    async with held.work().transaction() as session:
        asked = addresses_in(question, bare=True)
        given = await may_open(session, held, asked) if asked else asked
    return OnTheWeb(given=set(given), unread=_unread(question, asked - given))


async def research(held: HeldRun, question: str, clock: Callable[[], datetime]) -> Report:
    web = await on_the_web(held, question)

    def prepare(researcher: HeldRun) -> None:
        researcher.web = web

    task = SubTask(
        Role.RESEARCH,
        # Its own name, never the one you gave: it isn't told anything of yours
        prompt("research", "Jess"),
        f"Today is {clock():%Y-%m-%d}.\n\nThe question:\n{question}",
        Findings,
        grants_for(RunKind.AGENT, "researcher"),
        report_of,
        prepare,
        clock=clock,
    )
    report = await in_sub_run(held, task)
    if refused := Refused.of(web):
        async with held.record.transaction() as session:
            await suggest_home_route(session, refused)
    return report


def _unread(question: str, refused: set[str]) -> dict[str, str]:
    """Why, by address as `web_open` notes it. Not a bare name: Node.js is written as a site is, and is none."""
    whole, unread = addresses_in(question), dict[str, str]()
    for each in sorted(refused):
        if each not in whole and not urlsplit(each).path.strip("/"):
            continue
        try:
            unread[checked(each).address] = _NOT_YOURS
        except OutsideRulesError as error:
            unread[each] = str(error)
    return unread


async def may_open(session: AsyncSession, held: HeldRun, asked: set[str]) -> set[str]:
    """Of these, those the researcher may open. All, for a run that read nothing of anyone else's."""
    run = await session.get_one(Run, held.id, populate_existing=True)
    if not run.tainted:
        return asked
    texts: list[str] = []
    if held.about_chat_id is not None:
        # What you wrote in it, less what Jess wrote around your answers
        words = select(func.coalesce(Message.own_words, Message.text))
        words = words.where(Message.chat_id == held.about_chat_id, Message.author == "you")
        texts += (await session.execute(words)).scalars()
    if held.item_id is not None and not await outside_items(session, {held.item_id}, {held.item_id}):
        item = (await session.execute(select(Item.title, Item.body).where(Item.id == held.item_id))).first()
        texts += [each or "" for each in item or ()]
    known = {address for text in texts for address in addresses_in(text, bare=True)}
    return asked & (known | await _read_before(session, held))


async def _read_before(session: AsyncSession, held: HeldRun) -> set[str]:
    """The pages opened for this run, or for its chat."""
    parent = aliased(Run)
    chat_of = func.coalesce(parent.chat_id, parent.works_for_id)
    of_chat = and_(chat_of.is_not(None), chat_of == held.about_chat_id)
    query = (
        select(ToolCall.arguments["address"].astext)
        .join(Run, Run.id == ToolCall.run_id)
        .join(parent, parent.id == Run.parent_run_id)
        .where(ToolCall.tool == "web_open", ToolCall.status == "done", or_(parent.id == held.id, of_chat))
    )
    return {same(each) for each in (await session.execute(query)).scalars()}
