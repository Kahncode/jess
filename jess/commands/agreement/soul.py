"""The soul file (features §1, §16b): how you want Jess to talk. Optional, short, and yours."""

from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agreement.docs import ChangedSinceError, Text, TooLongError, find_doc, write_doc
from jess.commands.layer import Actor, Command, Done, execute
from jess.db.agreement_models import SOUL_CAP


class SoulView(BaseModel):
    # Empty: Jess keeps her usual voice
    body: str = ""
    # What a save must start from; None: never saved
    revision_id: UUID | None = None
    # The most characters it holds
    cap: int = SOUL_CAP


async def read_soul(session: AsyncSession) -> SoulView:
    row = await find_doc(session, "soul")
    return SoulView() if row is None else SoulView(body=row.body, revision_id=row.revision_id)


class SaveSoul(Command[SoulView]):
    """Save the soul file, started from `base_revision_id`: None when none was ever saved."""

    command = "agreement.save_soul"
    body: Text
    base_revision_id: UUID | None

    async def apply(self, session: AsyncSession) -> Done[SoulView]:
        if len(self.body) > SOUL_CAP:
            raise TooLongError(len(self.body), SOUL_CAP, "conversation")
        row = await find_doc(session, "soul", lock=True)
        body, current = (row.body, row.revision_id) if row else ("", None)
        if current != self.base_revision_id:
            raise ChangedSinceError(self.body, {"body": body}, current)
        if self.body != body:
            await write_doc(session, row, "soul", self.body)
        return Done("Changed my voice and character", await read_soul(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        base = (await read_soul(session)).revision_id
        saved = await execute(session, cls(body="Be brief.", base_revision_id=base), actor=Actor.YOU)
        return cls(body="Be brief and dry.", base_revision_id=saved.value.revision_id)
