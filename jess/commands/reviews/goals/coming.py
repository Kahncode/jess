"""
The goals review comes only while you have a goal for the year (D208): one that is added turns its next time on.

Looked at after each change to an item, so it reads two rows at most when nothing is to be done.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.followers import follow_tables
from jess.commands.reviews.keeping_time import queue_time
from jess.commands.routines.following import follow_hours
from jess.commands.routines.rows import has_yearly_goal, routine_of
from jess.commands.routines.spec import Shipped
from jess.db.routine_models import MadeRoutine
from jess.db.time_models import Routine, Wake


async def follow_goals(session: AsyncSession) -> None:
    made = select(MadeRoutine.id).where(MadeRoutine.shipped == Shipped.GOALS_REVIEW)
    if (routine_id := (await session.execute(made)).scalar_one_or_none()) is None:
        return
    query = select(func.count(Wake.id)).select_from(Routine).outerjoin(Wake, Wake.routine_id == Routine.id)
    query = query.where(Routine.name == routine_of(routine_id)).group_by(Routine.id)
    wakes = (await session.execute(query)).scalar_one_or_none()
    if wakes is None or bool(wakes) == await has_yearly_goal(session):
        return
    await follow_hours(session)
    await queue_time(session)


follow_tables({"items"}, follow_goals)
