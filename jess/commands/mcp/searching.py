"""
Searching the web with a connection's tools (tech §5.4, D181), as you pick them in Tools and models.

The researcher is given them as they are, whatever they are called. An address in what it gives one must be one it was
given itself, as for a page it opens: a page can't have your words sent to a site by a search tool either.
"""

import re
from collections.abc import Iterator
from typing import Self
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.mcp.tools import SaveTools
from jess.commands.mcp.views import ToolNotFoundError, tool_rows
from jess.commands.runs.on_the_web import OnTheWeb
from jess.commands.settings import ChangeSettings, WebSearch, read_settings
from jess.db.mcp_models import McpToolRow
from jess.web.addresses import NotGivenError, addresses_in, bare_in, same, spellings

_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:(?=//)", re.IGNORECASE)
# An address and nothing else, however it is written: with or without its scheme, a port, a name and a password
_ONLY_AN_ADDRESS = re.compile(
    r"(?:[a-z][a-z0-9+.-]*:)?(?://)?(?:[^\s/@]*@)?(?:(?:[\w-]+\.)+[a-z][\w-]*\.?|\d+(?:\.\d+){3})(?::\d+)?"
    r"(?:[/?#]\S*)?",
    re.IGNORECASE,
)


class OnlyReadsSearchError(CommandError):
    code = "tool_acts"

    def __init__(self) -> None:
        super().__init__("This tool does something, so it can't search: pick one that only reads")


class SearchWith(Command[WebSearch]):
    """These tools search the web from now on. None: Jess does, by itself."""

    command = "mcp.search_with"
    only_yours = True
    tool_ids: tuple[UUID, ...]

    async def apply(self, session: AsyncSession) -> Done[WebSearch]:
        rows = {each.id: each for each in await tool_rows(session)}
        if not rows.keys() >= set(self.tool_ids):
            raise ToolNotFoundError
        if any(rows[each].acts is not False for each in self.tool_ids):
            raise OnlyReadsSearchError
        for each in rows.values():
            if each.searches != (each.id in self.tool_ids):
                await session.execute(
                    update(McpToolRow).where(McpToolRow.id == each.id).values(searches=not each.searches)
                )
        by = WebSearch.CONNECTION if self.tool_ids else WebSearch.JESS
        await ChangeSettings(web_search=by).apply(session)
        said = "A connection searches the web now" if self.tool_ids else "Jess searches the web by itself now"
        return Done(said, by)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        saved = await SaveTools.example(session)
        [tool] = saved.tools
        reads = tool.model_copy(update={"pin": tool.pin.model_copy(update={"acts": False})})
        await execute(session, saved.model_copy(update={"tools": (reads,)}), actor=Actor.JESS)
        return cls(tool_ids=(next(each.id for each in await tool_rows(session, saved.server_id)),))


async def search_by_itself_again(session: AsyncSession) -> None:
    """When the last tool that searched is gone, or acts now: nothing else takes over by itself but what is free."""
    if (await read_settings(session)).web_search is not WebSearch.CONNECTION:
        return
    left = select(McpToolRow.id).where(McpToolRow.searches).limit(1)
    if (await session.execute(left)).first() is None:
        await ChangeSettings(web_search=WebSearch.JESS).apply(session)


def check_given(web: OnTheWeb, arguments: object) -> None:
    """
    NotGivenError: an address in them isn't one this run was given, word for word.

    A name in a sentence is let through, as in "Node.js": it is looked for, not opened.
    """
    for said in _texts(arguments):
        for address in _addresses(said):
            if web.given.isdisjoint(spellings(address)):
                raise NotGivenError


def _addresses(said: str) -> set[str]:
    found = addresses_in(said) | {same(each) for each in bare_in(said) if _leads_somewhere(each)}
    whole = said.strip()
    if _ONLY_AN_ADDRESS.fullmatch(whole):
        found.add(same(whole if _SCHEME.match(whole) else f"https://{whole.removeprefix('//')}"))
    return found


def _leads_somewhere(address: str) -> bool:
    """More than the name of a site."""
    return re.search(r"[/?#]", address.partition("://")[2].rstrip("/?#")) is not None


def _texts(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for name, each in value.items():
            yield from _texts(name)
            yield from _texts(each)
    elif isinstance(value, list):
        for each in value:
            yield from _texts(each)
