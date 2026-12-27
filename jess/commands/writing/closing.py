"""The matter of a line offered for a part, and closing those of a part that goes."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState
from jess.db.models import Decision

LINE_KIND = "writing.line"


def lines_of(part_id: UUID) -> str:
    """What the matters of the lines offered for the part start with."""
    return f"{LINE_KIND}:{part_id}:"


async def close_lines_of(session: AsyncSession, part_id: UUID) -> None:
    """In the command that removes the part: what is still offered for it is closed."""
    matter = Decision.matter_key.startswith(lines_of(part_id), autoescape=True)
    query = select(Decision).where(Decision.state == DecisionState.OPEN, matter).with_for_update()
    for row in (await session.execute(query)).scalars().all():
        await close(session, row, DecisionState.DISMISSED, None)
