"""The texts of how to work with you: what yours starts from, their lines, and how every run is told of them."""

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agreement.docs import find_doc
from jess.db.agreement_models import AgreementRevision
from jess.db.models import Space

# What suits most people. Yours is this until you save another
_TOGETHER = """\
Ask me only what you can't work out.
Keep small questions together.
When you disagree, say so once, then do it my way."""
_JUDGING = """\
Promises to other people and due dates come first.
Then what moves my goals.
Things under 5 minutes go together, in one go.
What I've moved three times: ask me what is in the way."""


class WorkingText(BaseModel):
    # Its first heading: working together
    together: str = ""
    # Its second: how to judge your tasks
    judging: str = ""
    # What a save must start from; None: never saved
    revision_id: UUID | None = None

    def lines(self) -> list[str]:
        """Each line with words, once."""
        said = (" ".join(line.split()) for text in (self.together, self.judging) for line in text.splitlines())
        return list(dict.fromkeys(line for line in said if line))


def _never_saved(space_id: UUID | None) -> WorkingText:
    return WorkingText(together=_TOGETHER, judging=_JUDGING) if space_id is None else WorkingText()


async def read_text(session: AsyncSession, space_id: UUID | None) -> WorkingText:
    """Yours, or a space's: empty when it has none."""
    row = await find_doc(session, "working", space_id)
    if row is None:
        return _never_saved(space_id)
    return WorkingText(together=row.body, judging=row.judging, revision_id=row.revision_id)


async def read_revision(session: AsyncSession, space_id: UUID | None, revision_id: UUID | None) -> WorkingText:
    """As it was at that revision; None: before it was first saved."""
    query = select(AgreementRevision).where(AgreementRevision.id == revision_id)
    row = (await session.execute(query)).scalar_one_or_none()
    if row is None:
        return _never_saved(space_id)
    return WorkingText(together=row.body, judging=row.judging, revision_id=row.id)


async def how_to_work(session: AsyncSession, space_id: UUID | None) -> str:
    """
    For the stable part of a run's prompt (tech §4.5): yours, then the space's when it works for one. Empty: nothing.

    Read once for a run, so that its prompt stays the same to its end.
    """
    parts = _told(await read_text(session, None), "")
    if space_id is not None and (own := _told(await read_text(session, space_id), " there")):
        name = (await session.execute(select(Space.name).where(Space.id == space_id))).scalar_one()
        parts += [
            f'# In their space "{name}"\n\nThis is about that space. Where it differs from the above, it wins.',
            *own,
        ]
    return "\n\n".join(parts)


def _told(text: WorkingText, where: str) -> list[str]:
    headings = (("How the user wants you to work with them", text.together), ("How to judge their tasks", text.judging))
    return [f"# {heading}{where}\n\n{said.strip()}" for heading, said in headings if said.strip()]
