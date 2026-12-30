"""What a researcher answers with (tech §5.4): what it wrote, held by code to the pages it read."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from jess.commands.runs.leases import HeldRun
from jess.outside.sources import Whose, declare
from jess.web.addresses import OutsideRulesError, checked, same

_ORDERS = "It seems to give me orders, or couldn't be checked for them, so I left it out"


class Claim(BaseModel):
    """One thing the answer says, with the page it is from."""

    says: Annotated[str, StringConstraints(min_length=1, max_length=1_000)]
    # Of the page, as `web_open` was given it
    address: Annotated[str, StringConstraints(max_length=5_000)]
    # The page's own words it relies on
    words: Annotated[str, StringConstraints(min_length=1, max_length=1_000)]


class Findings(BaseModel):
    """What the model writes. Every fact of the answer is in a claim."""

    answer: Annotated[str, StringConstraints(min_length=1, max_length=6_000)]
    claims: Annotated[list[Claim], Field(max_length=30)]


class PageUsed(BaseModel):
    address: str
    title: str


class PageUnread(BaseModel):
    address: str
    why: str


class Report(BaseModel):
    # Only what the claims say once one was dropped, and empty when none holds: the rest has no page behind it
    answer: str
    claims: list[Claim]
    # Those the claims are from
    pages: list[PageUsed]
    unread: list[PageUnread]
    # Every search failed, whatever stopped it, so nothing was looked for
    could_not_search: bool
    # Whatever is left in it: even an address it couldn't read may be a page's own choice
    untrusted: Literal[True] = True


declare(Report, Whose.WEB)
declare(Claim, Whose.WEB, "address")
declare(PageUsed, Whose.WEB, "address")
# Its words are code's
declare(PageUnread, Whose.WEB, "address", "why")


def report_of(held: HeldRun, findings: Findings) -> Report:
    """Without the claims whose page this run didn't read, nor those of a page kept from its model."""
    web = held.web
    assert web is not None  # noqa: S101 - a researcher's run
    read = {asked: page for asked, page in web.read.items() if page.address not in held.kept_out}
    claims = [
        each.model_copy(update={"address": read[at].address})
        for each in findings.claims
        if (at := _as_asked(each.address)) in read
    ]
    titles = {page.address: page.title for page in web.read.values()}
    unread = web.unread | dict.fromkeys(sorted(titles.keys() & held.kept_out), _ORDERS)
    whole = len(claims) == len(findings.claims) > 0
    return Report(
        answer=findings.answer if whole else "\n".join(each.says for each in claims),
        claims=claims,
        pages=[PageUsed(address=each, title=titles[each]) for each in dict.fromkeys(each.address for each in claims)],
        unread=[PageUnread(address=address, why=why) for address, why in unread.items()],
        could_not_search=web.refused > 0 and web.searched == 0,
    )


def _as_asked(address: str) -> str:
    try:
        return checked(same(address)).address
    except OutsideRulesError:
        return address
