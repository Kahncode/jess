"""
The commands on the page "How you write": yours alone (D145). No run may use one; a run's proposal is a card.

A save names the version of the part it started from, as one of how to work with you does (tech §2.6): when that part
changed since, it is refused with both versions. Another part may have changed: it stays as it is.
"""

from typing import Any, Self
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agreement.docs import TooLongError
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.people.views import Channel, get_company, get_person
from jess.commands.writing.closing import close_lines_of
from jess.commands.writing.kept import read_file, read_page, settle, write_page
from jess.commands.writing.page import (
    EVERYWHERE,
    MOST_PARTS,
    PART_CAP,
    About,
    NewPart,
    Part,
    PartText,
    WritingPage,
    everywhere,
    new_part,
    read_content,
)
from jess.db.connection_models import Connection


class PartView(NewPart):
    id: UUID
    # What a save must start from
    version: str


class WritingView(BaseModel):
    # The first holds everywhere, and is always there: only its text changes
    parts: list[PartView]
    # The most characters a part holds, and the most parts
    cap: int = PART_CAP
    most: int = MOST_PARTS


class PartNotFoundError(NotFoundError):
    code = "part_not_found"

    def __init__(self) -> None:
        super().__init__("No such part of how you write")


class PartNameTakenError(CommandError):
    code = "name_taken"

    def __init__(self) -> None:
        super().__init__("Another part has this name")


class TooManyPartsError(CommandError):
    code = "too_many"

    def __init__(self) -> None:
        super().__init__(f"How you write holds {MOST_PARTS} parts at most")


class PartChangedError(CommandError):
    """The part changed since: nothing was saved. Both versions come back."""

    code = "part_changed"

    def __init__(self, yours: dict[str, Any] | None, current: Part) -> None:
        super().__init__("This part changed while you were writing: yours isn't saved")
        self.yours, self.current = yours, current

    def details(self) -> dict[str, Any]:
        return {"yours": self.yours, "current": _view(self.current).model_dump(mode="json")}


def _view(part: Part) -> PartView:
    return PartView(**part.model_dump(), version=part.version)


def view_of(page: WritingPage) -> WritingView:
    return WritingView(parts=[_view(each) for each in page.every()])


async def read_writing(session: AsyncSession) -> WritingView:
    return view_of(await read_page(session))


def get_part(page: WritingPage, part_id: UUID) -> Part:
    if (part := page.find(part_id)) is None:
        raise PartNotFoundError
    return part


async def checked(session: AsyncSession, page: WritingPage, part: Part) -> WritingPage:
    """The page with the part, once it may be so. What it names that was there already may be gone since."""
    if len(part.text) > PART_CAP:
        raise TooLongError(len(part.text), PART_CAP, "text I write for you")
    same = page.named(part.name)
    if same is not None and same.id != part.id:
        raise PartNameTakenError
    before = page.find(part.id) or About()
    if part.connection_id is not None and part.connection_id != before.connection_id:
        query = select(exists().where(Connection.id == part.connection_id))
        if not (await session.execute(query)).scalar_one():
            raise AccountNotFoundError
    for person_id in set(part.people) - set(before.people):
        await get_person(session, person_id)
    for company_id in set(part.companies) - set(before.companies):
        await get_company(session, company_id)
    after = page.with_part(part)
    if len(after.parts) > max(MOST_PARTS, len(page.parts)):
        raise TooManyPartsError
    return after


class AccountNotFoundError(NotFoundError):
    code = "account_not_found"

    def __init__(self) -> None:
        super().__init__("No such connected account")


class WritingCommand[T](Command[T]):
    """What you changed in the file by hand comes first, as yours."""

    only_yours = True

    async def prepare(self, session: AsyncSession) -> None:
        await settle(session)


class AddPart(WritingCommand[WritingView]):
    """Add a part, for a place, an audience or both."""

    command = "writing.add_part"
    part: NewPart

    async def apply(self, session: AsyncSession) -> Done[WritingView]:
        was = await read_file(session)
        page = await checked(session, read_content(was), new_part(self.part))
        summary = f'Added "{self.part.name}" to how you write'
        await write_page(session, was, page, summary)
        return Done(summary, view_of(page))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        # Another name each time: an example may run beside another
        name = f"Email to clients {uuid7().hex[-8:]}"
        return cls(part=NewPart(name=name, channel=Channel.EMAIL, audience="clients", text="Formal."))


class ChangePart(WritingCommand[WritingView]):
    """Save a part whole: its text, its name, where it holds and for whom."""

    command = "writing.change_part"
    part_id: UUID
    part: NewPart
    base_version: str

    async def apply(self, session: AsyncSession) -> Done[WritingView]:
        if self.part_id == EVERYWHERE:
            raise PartNotFoundError
        part = Part(id=self.part_id, **self.part.model_dump())
        return await _save(session, part, self.base_version, self.part.model_dump(mode="json"))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        part = await _example_part(session)
        return cls(part_id=part.id, part=NewPart(name=part.name, text="Formal and short."), base_version=part.version)


class WriteEverywhere(WritingCommand[WritingView]):
    """Save the text of the part that holds everywhere."""

    command = "writing.write_everywhere"
    text: PartText
    base_version: str

    async def apply(self, session: AsyncSession) -> Done[WritingView]:
        return await _save(session, everywhere(self.text), self.base_version, {"text": self.text})

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        page = await read_page(session)
        return cls(text=f"{page.everywhere.text}\nShort sentences.", base_version=page.everywhere.version)


class RemovePart(WritingCommand[WritingView]):
    """Remove a part, with what is offered for it."""

    command = "writing.remove_part"
    part_id: UUID
    base_version: str

    async def apply(self, session: AsyncSession) -> Done[WritingView]:
        was = await read_file(session)
        page = read_content(was)
        part = get_part(page, self.part_id)
        if part.id == EVERYWHERE:
            raise PartNotFoundError
        if part.version != self.base_version:
            raise PartChangedError(None, part)
        await close_lines_of(session, part.id)
        page, summary = page.without(part.id), f'Removed "{part.name}" from how you write'
        await write_page(session, was, page, summary)
        return Done(summary, view_of(page))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        part = await _example_part(session)
        return cls(part_id=part.id, base_version=part.version)


async def _save(session: AsyncSession, part: Part, base_version: str, yours: dict[str, Any]) -> Done[WritingView]:
    was = await read_file(session)
    page = read_content(was)
    if (now := get_part(page, part.id)).version != base_version:
        raise PartChangedError(yours, now)
    page, summary = await checked(session, page, part), f'Changed how you write: "{part.name}"'
    await write_page(session, was, page, summary)
    return Done(summary, view_of(page))


async def _example_part(session: AsyncSession) -> PartView:
    added = await execute(session, await AddPart.example(session), actor=Actor.YOU)
    return added.value.parts[-1]
