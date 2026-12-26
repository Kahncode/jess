"""
The documents you write for Jess to read (tech §2.6), and their revisions.

They are read again and again, so a save over the cap is refused, never cut. As for an item's notes, a save names the
revision it started from: when another was saved in between, it is refused and both versions are given back.
"""

import uuid
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import StringConstraints
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.db.agreement_models import AgreementDoc, AgreementRevision
from jess.db.user import require_user

type Kind = Literal["soul", "working"]
# PostgreSQL stores no NUL. The caps are checked by the commands, to say how far over a text is
Text = Annotated[str, StringConstraints(pattern=r"^[^\x00]*$")]


class TooLongError(CommandError):
    status = 422
    code = "too_long"

    def __init__(self, length: int, cap: int, read: str) -> None:
        super().__init__(f"I read this in every {read}, so it holds {cap} characters at most: nothing changed")
        self.length, self.cap = length, cap

    def details(self) -> dict[str, Any]:
        return {"length": self.length, "cap": self.cap}


class ChangedSinceError(CommandError):
    """Another save came in between: nothing was saved. Both versions come back, as for an item's notes."""

    code = "body_changed"

    def __init__(self, yours: str | dict[str, str], current: dict[str, str], revision_id: UUID | None) -> None:
        super().__init__("This changed while you were writing: yours isn't saved")
        self.yours = yours
        self.current = {**current, "revision_id": None if revision_id is None else str(revision_id)}

    def details(self) -> dict[str, Any]:
        return {"yours": self.yours, "current": self.current}


async def find_doc(
    session: AsyncSession, kind: Kind, space_id: UUID | None = None, *, lock: bool = False
) -> AgreementDoc | None:
    """`lock`: of two saves from the same revision, the second finds it is no longer current."""
    query = select(AgreementDoc).where(AgreementDoc.kind == kind, AgreementDoc.space_id.is_not_distinct_from(space_id))
    query = query.execution_options(populate_existing=True)
    return (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()


async def write_doc(  # noqa: PLR0913 - what a document holds
    session: AsyncSession,
    row: AgreementDoc | None,
    kind: Kind,
    body: str,
    *,
    judging: str = "",
    space_id: UUID | None = None,
) -> None:
    """In the command that saves: the document, with a revision more. `row`: as it is now, locked; None: a first one."""
    user_id, revision_id = await require_user(session), uuid.uuid7()
    doc_id, texts = row.id if row else uuid.uuid7(), {"body": body, "judging": judging}
    if row is None:
        first = {"id": doc_id, "user_id": user_id, "kind": kind, "space_id": space_id}
        await session.execute(insert(AgreementDoc).values(**first, **texts, revision_id=revision_id))
    else:
        changed = update(AgreementDoc).where(AgreementDoc.id == doc_id)
        await session.execute(changed.values(**texts, revision_id=revision_id))
    kept = {"id": revision_id, "user_id": user_id, "doc_id": doc_id}
    await session.execute(insert(AgreementRevision).values(**kept, **texts))
