"""
A change to the brain that a run which read someone else's words may only propose (features §16, D136).

A fact corrected or forgotten, or one added to the core facts. The card has the whole text of each: your yes makes it
something you said, so nothing of it may be hidden.
"""

import hashlib
import json
from typing import Any, Self

from pydantic import model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.facts import CorrectFact, FactNotFoundError, FactText, ForgetFact, RememberFact
from jess.commands.brain.known import Confidence, Known
from jess.commands.brain.known import Fact as KnownFact
from jess.commands.brain.page import Page
from jess.commands.brain.pages import BrainCommand, PagePath, example_page, read_content
from jess.commands.brain.paths import CORE_FACTS, name_of
from jess.commands.brain.read import PageNotFoundError
from jess.commands.brain.recorded import refuse_over_cap, today
from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Command, Done
from jess.commands.proposals.asking import ChangedSinceAskedError, propose

# What one line of a card holds
_LINE = 200


class ApprovedFact(BrainCommand[None]):
    """The change on the card. Refused when the page no longer says what the card said it did."""

    command = "proposals.change_fact"
    path: PagePath
    # What the page says now; None: a new fact
    was: FactText | None
    # What it says from now on; None: the fact is forgotten
    to: FactText | None

    @model_validator(mode="after")
    def _a_change(self) -> Self:
        if self.was is None and self.to is None:
            msg = "A fact is added, corrected or forgotten"
            raise ValueError(msg)
        return self

    async def apply(self, session: AsyncSession) -> Done[None]:
        try:
            done = await self._change().apply(session)
        except (FactNotFoundError, PageNotFoundError) as error:
            raise ChangedSinceAskedError from error
        return Done(done.summary, None)

    def _change(self) -> Command[Any]:
        if self.to is None:
            assert self.was is not None  # noqa: S101 - a change has one of the two
            return ForgetFact(path=self.path, text=self.was)
        if self.was is None:
            return RememberFact(path=self.path, text=self.to, confidence=Confidence.STATED)
        return CorrectFact(path=self.path, fact_text=self.was, text=self.to, confidence=Confidence.STATED)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        page = await example_page(session)
        return cls(path=page.path, was=page.facts[0].text, to="Opens at ten")


class FactKind(ApprovalKind):
    name = "proposals.fact"
    own_times = ("expires_at",)
    undated = "Nothing changes until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, ApprovedFact):
            msg = f"{self.name} approves a change to what the brain says"
            raise TypeError(msg)
        core = action.path == CORE_FACTS
        verb = "Add" if action.was is None else "Forget" if action.to is None else "Correct"
        about = "the core facts" if core else f'"{name_of(action.path)}"'
        title = f"{verb} a fact {'in' if core else 'about'} {about}?"
        facts = _whole("Now", action.was) + _whole("New", action.to)
        return ApprovePayload(title=title, facts=facts, yes_label=verb, no_label="Keep as is")


def _whole(label: str, text: str | None) -> list[Fact]:
    """All of it, on as many lines as it takes."""
    parts, left = [], text or ""
    while left:
        # At a space when there is one: a line's own are stripped
        at = len(left) if len(left) <= _LINE else (left.rfind(" ", 1, _LINE) + 1 or _LINE)
        parts.append(left[:at])
        left = left[at:]
    return [Fact(label=label if number == 0 else "…", value=part) for number, part in enumerate(parts)]


FACT = register_kind(FactKind())


async def propose_fact(session: AsyncSession, path: str, was: str | None, to: str | None) -> DecisionView | None:
    """Ask for this change. None: you said no to it. One the core facts have no room for is refused, never asked."""
    action = ApprovedFact(path=path, was=was, to=to)
    if path == CORE_FACTS and action.to is not None:
        await _refuse_without_room(session, action.was, action.to)
    matter = json.dumps([path, was if was is not None else to, action.to is None])
    return await propose(session, FACT, action, hashlib.sha256(matter.encode()).hexdigest())


async def _refuse_without_room(session: AsyncSession, was: str | None, to: str) -> None:
    """`CoreFactsFullError`, with the size a yes would make."""
    page = Page.read(await read_content(session, CORE_FACTS) or b"")
    fact = KnownFact(to, Known(Confidence.STATED, on=await today(session)))
    after = page.with_fact(fact) if was is None else page.correcting(was, fact)
    if after is not None and after != page:
        refuse_over_cap(CORE_FACTS, after)
