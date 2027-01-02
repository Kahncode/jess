"""
What an interview would change in the page, on one card (features §14, D145): your tap saves it, whole and as shown.

Code refuses what the page never holds: the name of someone you know, an address, an amount, a date.
"""

import hashlib
import textwrap
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Command, CommandError, Done
from jess.commands.people.views import Channel
from jess.commands.proposals.asking import ChangedSinceAskedError, propose
from jess.commands.proposals.routines import TooLongToShowError
from jess.commands.settings import read_settings
from jess.commands.writing.commands import checked
from jess.commands.writing.facts import name_words, private_in
from jess.commands.writing.interviews import CHANGE_KIND, changes_of
from jess.commands.writing.kept import read_file, read_page, settle, write_page
from jess.commands.writing.page import About, NewPart, Part, PartName, PartText, WritingPage, new_part, read_content
from jess.db.connection_models import Connection
from jess.db.people_models import Organisation, Person

# What fits in a fact, and how many a card holds
_LONG, _MOST = 200, 20
_CHANNELS = {
    Channel.EMAIL: "Email",
    Channel.PHONE: "Text messages",
    Channel.SLACK: "Slack",
    Channel.WHATSAPP: "WhatsApp",
    Channel.LINKEDIN: "LinkedIn",
}


class HoldsPrivateError(CommandError):
    status = 422
    code = "holds_facts"

    def __init__(self, found: list[str]) -> None:
        super().__init__(f"The page says how they write, never what about. Leave out: {'; '.join(found[:20])}")


class PartWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # That of a part of the page, whose text this replaces; another one is a new part
    name: PartName
    text: PartText
    # Of a new part: where it holds, and who for in a word or two, such as "clients"
    channel: Channel | None = None
    connection_id: UUID | None = None
    audience: Annotated[str, Field(max_length=60)] = ""


class WritingWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parts: Annotated[list[PartWanted], Field(min_length=1, max_length=8)]

    @model_validator(mode="after")
    def _each_part_once(self) -> Self:
        if len({each.name.casefold() for each in self.parts}) != len(self.parts):
            msg = "Give each part once, with its whole new text"
            raise ValueError(msg)
        return self


class PartChange(BaseModel):
    model_config = ConfigDict(frozen=True)
    # The part as it was when Jess asked. None: a new one
    was: Part | None
    to: Part


class ApprovedWriting(Command[None]):
    """The changes on the card. Refused when one of its parts isn't as it was when Jess asked."""

    command = "writing.change_page"
    only_yours = True
    changes: tuple[PartChange, ...]
    # The connected accounts named on the card, by id
    accounts: dict[UUID, str]

    async def prepare(self, session: AsyncSession) -> None:
        await settle(session)

    async def apply(self, session: AsyncSession) -> Done[None]:
        was = await read_file(session)
        page = read_content(was)
        for each in self.changes:
            if page.find(each.to.id) != each.was:
                raise ChangedSinceAskedError
            page = await checked(session, page, each.to)
        names = ", ".join(f'"{each.to.name}"' for each in self.changes)
        summary = f"Changed how you write: {names}"
        await write_page(session, was, page, summary)
        return Done(summary, None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        everywhere = (await read_page(session)).everywhere
        to = everywhere.model_copy(update={"text": "Answers first."})
        new = new_part(NewPart(name="To friends", audience="friends", text="No sign-off."))
        return cls(changes=(PartChange(was=everywhere, to=to), PartChange(was=None, to=new)), accounts={})


class WritingKind(ApprovalKind):
    name = CHANGE_KIND
    own_times = ("expires_at",)
    undated = "Nothing changes until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, ApprovedWriting):
            msg = f"{self.name} approves a change to how you write"
            raise TypeError(msg)
        return ApprovePayload(
            title="Change how you write?", facts=_facts(action), yes_label="Save", no_label="Keep as is"
        )


WRITING = register_kind(WritingKind())


def _facts(action: ApprovedWriting) -> list[Fact]:
    """Each part's text in full: it is what every draft follows."""
    found: list[tuple[str, str]] = []
    for each in action.changes:
        label = f'New part "{each.to.name}"' if each.was is None else each.to.name
        lines = [line for line in each.to.text.splitlines() if line.strip()]
        pieces = [piece for line in lines for piece in textwrap.wrap(line, _LONG, break_on_hyphens=False)]
        found += [(label if at == 0 else "And", piece) for at, piece in enumerate(pieces or ["Nothing any more"])]
        if each.was is None and (where := _where(each.to, action.accounts)):
            found.append(("For", where))
    return [Fact(label=label, value=value) for label, value in found]


def _where(part: Part, accounts: dict[UUID, str]) -> str:
    channel = _CHANNELS[part.channel] if part.channel else ""
    account = f"from {accounts.get(part.connection_id, 'an account')}" if part.connection_id else ""
    audience = f"to {part.audience}" if part.audience else ""
    return " ".join(each for each in (channel, account, audience) if each)[:_LONG]


async def names_known(session: AsyncSession) -> set[str]:
    """The words of the names of everyone you know, less those of your own."""
    people = (await session.execute(select(Person.name))).scalars().all()
    companies = (await session.execute(select(Organisation.name))).scalars().all()
    return name_words([*people, *companies], name_words([(await read_settings(session)).name or ""]))


async def propose_writing(session: AsyncSession, interview_id: UUID, wanted: WritingWanted) -> DecisionView | None:
    """Ask for it. None when there is nothing to ask: the page says so already, or you said no to this very change."""
    known = await names_known(session)
    if private := [each for one in wanted.parts for text in _texts(one) for each in private_in(text, known)]:
        raise HoldsPrivateError(private)
    page = await read_page(session)
    changes = [each for each in _changes(page, wanted) if each.to != each.was]
    if not changes:
        return None
    # What the yes would refuse is refused now, to whoever asks for it
    after = page
    for each in changes:
        after = await checked(session, after, each.to)
    named = {each.to.connection_id for each in changes if each.to.connection_id}
    query = select(Connection.id, Connection.name).where(Connection.id.in_(named))
    accounts = {row.id: row.name for row in await session.execute(query)}
    action = ApprovedWriting(changes=tuple(changes), accounts=accounts)
    if len(_facts(action)) > _MOST:
        raise TooLongToShowError
    said = "\n".join(sorted(each.to.name.casefold() for each in changes))
    about = changes_of(interview_id).removeprefix(f"{CHANGE_KIND}:") + hashlib.sha256(said.encode()).hexdigest()[:32]
    return await propose(session, WRITING, action, about)


def _texts(part: PartWanted) -> tuple[str, str, str]:
    return part.name, part.audience, part.text


def _changes(page: WritingPage, wanted: WritingWanted) -> list[PartChange]:
    found: list[PartChange] = []
    for each in wanted.parts:
        was = page.named(each.name)
        if was is not None:
            # Where it holds and for whom stay as you set them
            found.append(PartChange(was=was, to=was.model_copy(update={"text": each.text})))
        else:
            about = About(channel=each.channel, connection_id=each.connection_id, audience=each.audience)
            new = NewPart(**about.model_dump(), name=each.name, text=each.text)
            found.append(PartChange(was=None, to=new_part(new)))
    return found
