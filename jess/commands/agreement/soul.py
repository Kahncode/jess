"""
The soul file (features §1, §16b): how you want Jess to talk. Optional, short, and yours.

It is read in every conversation, so a save over its cap is refused, never cut. As for an item's notes, a save names
the revision it started from: when another was saved in between, it is refused and both versions are given back.
"""

import uuid
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, StringConstraints
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.db.agreement_models import SOUL_CAP, AgreementDoc, AgreementRevision
from jess.db.user import require_user

_KIND = "soul"


class SoulTooLongError(CommandError):
    status = 422
    code = "too_long"

    def __init__(self, length: int) -> None:
        super().__init__(
            f"I read this in every conversation, so it holds {SOUL_CAP} characters at most: nothing changed"
        )
        self.length = length

    def details(self) -> dict[str, Any]:
        return {"length": self.length, "cap": SOUL_CAP}


class SoulChangedError(CommandError):
    """Another save came in between: nothing was saved. Both versions come back, as for an item's notes."""

    code = "body_changed"

    def __init__(self, yours: str, current: str, current_revision_id: UUID | None) -> None:
        super().__init__("The notes changed while you were writing: yours aren't saved")
        self.yours, self.current, self.current_revision_id = yours, current, current_revision_id

    def details(self) -> dict[str, Any]:
        current_id = None if self.current_revision_id is None else str(self.current_revision_id)
        return {"yours": self.yours, "current": {"body": self.current, "revision_id": current_id}}


class SoulView(BaseModel):
    # Empty: Jess keeps her usual voice
    body: str = ""
    # What a save must start from; None: never saved
    revision_id: UUID | None = None
    # The most characters it holds
    cap: int = SOUL_CAP


async def read_soul(session: AsyncSession) -> SoulView:
    row = (await session.execute(_query())).scalar_one_or_none()
    return SoulView() if row is None else SoulView(body=row.body, revision_id=row.revision_id)


def _query() -> Any:  # noqa: ANN401 - a select, locked or not
    return select(AgreementDoc).where(AgreementDoc.kind == _KIND).execution_options(populate_existing=True)


class SaveSoul(Command[SoulView]):
    """Save the soul file, started from `base_revision_id`: None when none was ever saved."""

    command = "agreement.save_soul"
    # PostgreSQL stores no NUL. The cap is checked below, to say how far over it is
    body: Annotated[str, StringConstraints(pattern=r"^[^\x00]*$")]
    base_revision_id: UUID | None

    async def apply(self, session: AsyncSession) -> Done[SoulView]:
        if len(self.body) > SOUL_CAP:
            raise SoulTooLongError(len(self.body))
        user_id = await require_user(session)
        # Locked: of two saves from the same revision, the second finds it is no longer current
        row = (await session.execute(_query().with_for_update())).scalar_one_or_none()
        body, current = (row.body, row.revision_id) if row else ("", None)
        if current != self.base_revision_id:
            raise SoulChangedError(self.body, body, current)
        if self.body != body:
            revision_id, doc_id = uuid.uuid7(), row.id if row else uuid.uuid7()
            if row is None:
                first = {"id": doc_id, "user_id": user_id, "kind": _KIND}
                await session.execute(insert(AgreementDoc).values(**first, body=self.body, revision_id=revision_id))
            else:
                changed = update(AgreementDoc).where(AgreementDoc.id == doc_id)
                await session.execute(changed.values(body=self.body, revision_id=revision_id))
            kept = {"id": revision_id, "user_id": user_id, "doc_id": doc_id, "body": self.body}
            await session.execute(insert(AgreementRevision).values(**kept))
        return Done("Changed my voice and character", await read_soul(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        base = (await read_soul(session)).revision_id
        saved = await execute(session, cls(body="Be brief.", base_revision_id=base), actor=Actor.YOU)
        return cls(body="Be brief and dry.", base_revision_id=saved.value.revision_id)
