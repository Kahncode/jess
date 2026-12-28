"""What the Inbox shows beside a card about the plan (daily-1-planning.js): data alone, the app writes the words."""

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.planned import ComesAfter, DayLeft, MoveBeside, MovesBeside, NoFitBeside
from jess.commands.items.common import get_item
from jess.commands.items.projects import project_of
from jess.commands.planning.offers import NoPlace, Offer
from jess.commands.scheduling.kinds import HoursRule
from jess.commands.scheduling.rules import list_rules
from jess.commands.scheduling.windows import list_windows


async def beside_card(session: AsyncSession, about: Offer | NoPlace) -> NoFitBeside | MovesBeside:
    if isinstance(about, Offer):
        moves = [
            MoveBeside(
                item_id=each.item_id,
                title=each.title,
                was_starts_at=each.was.starts_at if each.was else None,
                now_starts_at=each.now.starts_at if each.now else None,
            )
            for each in (*about.moves, *about.stuck)
        ]
        return MovesBeside(item_id=about.item_id, due=about.due, moves=moves)
    item = await get_item(session, about.item_id)
    return NoFitBeside(
        item_id=about.item_id,
        due=about.due,
        minutes=about.minutes,
        after=[ComesAfter(title=each.title, starts_at=each.starts_at) for each in about.after],
        project=await project_of(session, item.parent_id),
        days=[DayLeft(day=each.day, free_minutes=each.minutes, away=each.away) for each in about.days],
        exception_at=about.at.starts_at if about.at else None,
        outside=await _outside(session, about),
    )


async def _outside(session: AsyncSession, about: NoPlace) -> list[str]:
    rules = await list_rules(session, about.rule_id) if about.rule_id else []
    if not rules or not isinstance(rules[0].parameters, HoursRule):
        return []
    windows = rules[0].parameters.windows
    return [each.name for each in await list_windows(session) if each.id in windows]
