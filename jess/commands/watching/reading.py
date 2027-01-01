"""What a watch looks at, read now: a page of the web under the rules of the web, or the answer of a tool that reads."""

from dataclasses import dataclass
from typing import Any, Self
from urllib.parse import urlsplit
from uuid import UUID

from jess.commands.conditions.watch_state import plain_line
from jess.commands.decisions.beside import FoundIn
from jess.commands.layer import CommandError
from jess.commands.mcp.apis.asking import check_arguments
from jess.commands.mcp.using import answer_of, read_usable, read_whole
from jess.commands.runs.leases import HeldRun
from jess.db.reminder_models import Condition
from jess.providers.problems import ProviderError


class UnreadError(CommandError):
    """It couldn't be read. Nobody knows whether what is waited for happened."""

    code = "watch_unread"


@dataclass(frozen=True)
class Target:
    page: str | None = None
    tool_id: UUID | None = None
    arguments: dict[str, Any] | None = None

    @classmethod
    def of(cls, condition: Condition) -> Self:
        return cls(condition.page, condition.tool_id, condition.arguments)


@dataclass(frozen=True)
class Read:
    text: str
    # Where it is, for the check that looks for orders in it; its name is the page's address or the service's name
    found_in: FoundIn
    # A page's address once its redirects were followed
    lands: str | None = None

    @property
    def name(self) -> str:
        return self.found_in.name or ""


async def read_now(held: HeldRun, target: Target, lands: str | None = None) -> Read:
    """`lands`: where the page was at first. Raises `UnreadError`, whatever stopped it."""
    try:
        found = await (_page(held, target.page) if target.page is not None else _service(held, target))
    except (CommandError, ProviderError) as error:
        raise UnreadError(plain_line(str(error)).partition(". ")[0]) from error
    if lands is not None and found.lands is not None and _place(found.lands) != _place(lands):
        msg = "The page leads to another one now"
        raise UnreadError(msg)
    return found


def _place(address: str) -> tuple[str, str]:
    found = urlsplit(address)
    return found.netloc.removeprefix("www."), found.path.rstrip("/")


async def _page(held: HeldRun, address: str) -> Read:
    from jess.web.reading import read_page  # noqa: PLC0415 - the web uses the commands

    page = await read_page(held, address)
    text = f"{page.title}\n\n{page.text}" if page.title else page.text
    return Read(text, FoundIn(place="web", name=page.address), page.address)


async def _service(held: HeldRun, target: Target) -> Read:
    assert target.tool_id is not None  # noqa: S101 - the table's check: a page, or a tool
    arguments = target.arguments or {}
    async with held.record.transaction() as session:
        usable = await read_usable(session, target.tool_id)
    check_arguments(usable.pin, arguments)
    text, failed = await read_whole(held.record, held.client, usable, arguments)
    answer = answer_of(usable, text, failed=failed)
    if answer.failed or not answer.text.strip():
        msg = f"{usable.service} answered with an error" if answer.failed else f"{usable.service} answered nothing"
        raise UnreadError(msg)
    return Read(answer.text, FoundIn(place="tool", id=usable.server_id, name=usable.service))
