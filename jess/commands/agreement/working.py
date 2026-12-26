"""
How to work with you (features §6, §16b; D112): one page with two headings, working together and how to judge your tasks.

One for you, which starts with what suits most people, and optionally one per space, read after yours. Every run reads
them (`how_to_work`); code never acts on their words (D106). A line that sounds strict is offered as a scheduling rule
(`strict`), which only your answer makes.
"""

from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agreement.docs import ChangedSinceError, Text, TooLongError, find_doc, write_doc
from jess.commands.agreement.strict import close_gone
from jess.commands.agreement.strict_job import look_after
from jess.commands.agreement.texts import WorkingText, read_text
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.scheduling.scope import Scope, named
from jess.db.agreement_models import WORKING_CAP, AgreementDoc, AgreementRevision
from jess.db.models import Space


class SpaceWorking(WorkingText):
    space_id: UUID


class WorkingView(BaseModel):
    yours: WorkingText
    # Of each space that ever had its own. One with both texts empty counts for nothing
    spaces: list[SpaceWorking]
    # The most characters each holds, its two texts together
    cap: int = WORKING_CAP


async def read_working(session: AsyncSession) -> WorkingView:
    query = select(AgreementDoc).join(Space, Space.id == AgreementDoc.space_id).order_by(Space.created_at, Space.id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars()
    spaces = [
        SpaceWorking(space_id=row.space_id, together=row.body, judging=row.judging, revision_id=row.revision_id)
        for row in rows
        if row.space_id is not None
    ]
    return WorkingView(yours=await read_text(session, None), spaces=spaces)


async def forget_page(session: AsyncSession, space_id: UUID) -> None:
    """In the command that removes the space: its page goes, and what is offered from it is closed."""
    await close_gone(session, space_id, ())
    if (row := await find_doc(session, "working", space_id, lock=True)) is not None:
        await session.execute(delete(AgreementRevision).where(AgreementRevision.doc_id == row.id))
        await session.execute(delete(AgreementDoc).where(AgreementDoc.id == row.id))


class SaveWorking(Command[WorkingView]):
    """Save your page, or a space's, started from `base_revision_id`: None when it was never saved."""

    command = "agreement.save_working"
    space_id: UUID | None = None
    together: Text
    judging: Text
    base_revision_id: UUID | None

    async def apply(self, session: AsyncSession) -> Done[WorkingView]:
        if (length := len(self.together) + len(self.judging)) > WORKING_CAP:
            raise TooLongError(length, WORKING_CAP, "conversation")
        scope, _ = await named(session, Scope(space_id=self.space_id))
        row = await find_doc(session, "working", self.space_id, lock=True)
        now = await read_text(session, self.space_id)
        texts = {"together": self.together, "judging": self.judging}
        if now.revision_id != self.base_revision_id:
            raise ChangedSinceError(texts, {"together": now.together, "judging": now.judging}, now.revision_id)
        if texts != {"together": now.together, "judging": now.judging}:
            await write_doc(session, row, "working", self.together, judging=self.judging, space_id=self.space_id)
            await close_gone(session, self.space_id, (await read_text(session, self.space_id)).lines())
            await look_after(session, self.space_id, now.revision_id)
        where = f' in "{scope.name}"' if scope.name else ""
        return Done(f"Changed how to work with you{where}", await read_working(session), space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        first = await execute(session, await _first(cls, session), actor=Actor.YOU)
        base = first.value.yours.revision_id
        return cls(together="Ask me one thing at a time.", judging="Promises come first.", base_revision_id=base)


async def _first(command: type[SaveWorking], session: AsyncSession) -> SaveWorking:
    base = (await read_text(session, None)).revision_id
    return command(together="Ask me less.", judging="Due dates come first.", base_revision_id=base)
