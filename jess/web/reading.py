"""
One page, read (tech §5.4): fetched in the sandbox without cookies or keys, and turned into text there.

The program follows no redirect: each one is checked here as a new address, and has a way out of its own, to its host
alone. A PDF goes to the process that reads files (`jess.parsing`).
"""

import tempfile
from enum import StrEnum
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urljoin

from pydantic import BaseModel, ValidationError

from jess.commands.layer import CommandError
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.on_the_web import PageRead
from jess.parsing import Limits, ParseError, parse
from jess.web.addresses import Checked, checked
from jess.web.outing import go_out
from jess.web.route import REFUSALS, route_now, used_home
from shared.home_contract import Route

_MOST_REDIRECTS = 5
_MOST_BYTES, MOST_TEXT = 10_000_000, 200_000
_PDF = "page.pdf"
# How long a site may take to answer
_SECONDS = {Route.DIRECT: 20, Route.HOME: 8}
# Also what the way home itself says of a site it can't reach
_NOT_FROM_HOME = REFUSALS | {HTTPStatus.BAD_GATEWAY, HTTPStatus.GATEWAY_TIMEOUT}
_LIMITS = Limits(pages=200, pictures=200, characters=1_000_000)


class Why(StrEnum):
    TOO_BIG = "This page is too big to read"
    NOT_TEXT = "This isn't a page of text"
    UNREACHABLE = "This page didn't answer"
    REFUSED = "The site refused this page"
    TOO_LONG = "This page took too long, or couldn't be read"
    BROKEN = "This page couldn't be read"
    ENDLESS = "This page leads from one address to another without end"
    NOWHERE = "This page leads nowhere"
    EMPTY = "This page has no text without its scripts"


class PageUnreadError(CommandError):
    code = "page_unread"

    def __init__(self, why: str) -> None:
        super().__init__(f"{why}. Say it is unread, never what it may say")
        self.why = why


class _Fetched(BaseModel):
    """What the program says, from a page that may have taken it over."""

    status: int
    location: str | None = None
    title: str = ""
    text: str = ""
    pdf: bool = False
    problem: str | None = None


# As the program says it
_PROBLEMS = {"too_big": Why.TOO_BIG, "not_text": Why.NOT_TEXT, "unreachable": Why.UNREACHABLE}


async def read_page(held: HeldRun, address: str, *, most_text: int = MOST_TEXT) -> PageRead:
    """Raises `OutsideRulesError` for an address, or a redirect, outside the rules, and `PageUnreadError`."""
    to, route = checked(address), await route_now(held)
    for _ in range(_MOST_REDIRECTS + 1):
        found = await _from_home(held, to, most_text) if route is Route.HOME else None
        if found is None:
            # From here on, its redirects too: a page goes back to the server once
            route, found = Route.DIRECT, await _fetch(held, to, Route.DIRECT, most_text)
        fetched, pdf = found
        if fetched.location is None:
            if route is Route.DIRECT:
                _note_answer(held, to, fetched)
            return await _page(to, fetched, pdf, most_text)
        to = checked(_led_to(to.address, fetched.location))
    raise PageUnreadError(Why.ENDLESS)


def _led_to(address: str, location: str) -> str:
    try:
        return urljoin(address, location)
    except ValueError:
        raise PageUnreadError(Why.NOWHERE) from None


async def _from_home(held: HeldRun, to: Checked, most_text: int) -> tuple[_Fetched, bytes | None] | None:
    """None: it was refused there, or had no answer in time."""
    try:
        found = await _fetch(held, to, Route.HOME, most_text)
    except PageUnreadError:
        return None
    if found[0].status in _NOT_FROM_HOME or found[0].problem == "unreachable":
        return None
    await used_home(held)
    return found


def _note_answer(held: HeldRun, to: Checked, fetched: _Fetched) -> None:
    """For the card that proposes your home: which sites answered the server, and which of them refused it."""
    if held.web is None or fetched.status == 0:
        return
    held.web.answered_direct.add(to.host)
    if fetched.status in REFUSALS:
        held.web.refused_direct.add(to.host)


async def _fetch(held: HeldRun, to: Checked, route: Route, most_text: int) -> tuple[_Fetched, bytes | None]:
    arguments = [to.address, str(_MOST_BYTES), str(most_text), str(_SECONDS[route])]
    ended = await go_out(held, "read_page", arguments, [to.host], route)
    if ended is None:
        raise PageUnreadError(Why.TOO_LONG)
    try:
        return _Fetched.model_validate_json(ended.out), ended.files.get(_PDF)
    except ValidationError:
        raise PageUnreadError(Why.BROKEN) from None


async def _page(to: Checked, fetched: _Fetched, pdf: bytes | None, most_text: int) -> PageRead:
    if fetched.problem is not None:
        raise PageUnreadError(_PROBLEMS.get(fetched.problem, Why.BROKEN))
    if fetched.status != HTTPStatus.OK:
        raise PageUnreadError(Why.REFUSED)
    text = await _of_pdf(pdf) if fetched.pdf and pdf else fetched.text[:most_text]
    text = text.replace("\0", "").strip()
    if not text:
        raise PageUnreadError(Why.EMPTY)
    return PageRead(to.address, " ".join(fetched.title.replace("\0", "").split())[:300], text)


async def _of_pdf(content: bytes) -> str:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / _PDF
        path.write_bytes(content)
        try:
            parsed = await parse(path, _LIMITS)
        except ParseError as error:
            raise PageUnreadError(str(error).rstrip(".")) from None
    return "\n\n".join(each.text for each in parsed.parts)[:MOST_TEXT]
