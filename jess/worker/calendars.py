"""The worker's loop over the calendars: it queues the sync of each account and the read of each mailbox that is due, the reading of what you sent before, the check of writes cut short, and turns on the daily check of the plan, the look for what slipped, the sorting of new mail, following up on emails, the notes before meetings, finding trips, the research before tasks, keeping in touch, the tidying of the brain and the upkeep of scripts and skills, and adds the routines Jess ships to an instance set up before them (`jess.commands.calendars`)."""

import asyncio
from datetime import UTC, datetime

from jess.commands.calendars.polling import queue_due
from jess.commands.calendars.settling import queue_settling
from jess.commands.mail.polling import queue_due_mail
from jess.commands.mail_follow_ups.routine import turn_on as follow_up
from jess.commands.mail_sorting.routine import turn_on as sort_mail
from jess.commands.meeting_notes.routine import turn_on as make_notes
from jess.commands.pace.learning import turn_on as learn_pace
from jess.commands.people.looking_back import queue_looking_back
from jess.commands.people.touch_routine import turn_on as keep_in_touch
from jess.commands.planning.checking import turn_on
from jess.commands.planning.end_of_day import turn_on as look_for_slipped
from jess.commands.research.routine import turn_on as research_tasks
from jess.commands.routines.shipped import ship
from jess.commands.slow_burn.preparing import turn_on as prepare_slow_burn
from jess.commands.tidying.routine import turn_on as tidy_the_brain
from jess.commands.trips.routine import turn_on as find_trips
from jess.commands.upkeep.routine import turn_on as keep_in_order
from jess.db.database import Database
from jess.db.pause import is_read_only
from jess.db.user import act_for_instance_user
from shared.core.logging import get_logger

INTERVAL_SECONDS = 15.0


async def poll_pass(database: Database, now: datetime) -> None:
    """Queue what is due: nothing during an update, or before the user exists."""
    async with database.transaction() as session:
        if not await is_read_only(session) and await act_for_instance_user(session) is not None:
            await queue_due(session, now)
            await queue_due_mail(session, now)
            await queue_looking_back(session, now)
            await queue_settling(session, now)
            await turn_on(session, now)
            await look_for_slipped(session, now)
            await learn_pace(session, now)
            await sort_mail(session, now)
            await follow_up(session, now)
            await make_notes(session, now)
            await find_trips(session, now)
            await research_tasks(session, now)
            await keep_in_touch(session, now)
            await tidy_the_brain(session, now)
            await keep_in_order(session, now)
            await prepare_slow_burn(session, now)
            await ship(session)


async def watch_calendars(database: Database) -> None:
    """Every few seconds, until cancelled. An outage is logged, and the next pass tries again."""
    while True:
        try:
            await poll_pass(database, datetime.now(UTC))
        except Exception as error:  # noqa: BLE001 - an outage must not stop the worker
            get_logger().warning("The worker could not queue the calendars' syncs", error=repr(error))
        await asyncio.sleep(INTERVAL_SECONDS)
