"""When a routine runs and what is in it, in words: on a card that asks for it, and in Automations."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.specs import ItemStatusIs, ReplyArrives
from jess.commands.conditions.words import status_word
from jess.commands.routines.kinds import PART_KINDS
from jess.commands.routines.schedule import (
    ConditionMet,
    FileAdded,
    Follows,
    FollowsHours,
    MeetingEnded,
    NewMail,
    Schedule,
    StartsOn,
    WhenHappens,
)
from jess.commands.routines.spec import OwnPart, PartSpec, RoutineView, ScriptPart, SkillPart
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.item_models import Item
from jess.db.mail_models import EmailRow

_DAYS = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")
_FOLLOWS = {
    Follows.FIRST_WINDOW: "When your first window of the day starts",
    Follows.WORK_END: "When work ends",
    Follows.WORK_WEEK_END: "Two hours before your work week ends",
    Follows.QUARTER_END: "When work starts, on the first work day of each quarter's last week",
}
_NEW_PAGES = {"each_time": "a new page each time, from", "each_week": "a new page each week, from", None: "on"}


async def schedule_words(session: AsyncSession, schedule: Schedule) -> str:
    if isinstance(schedule, WhenHappens):
        return f"{await starts_on_words(session, schedule.event)}. Several at once make one run"
    if isinstance(schedule, FollowsHours):
        return _FOLLOWS[schedule.follows]
    days = ", ".join(_DAYS[day] for day in schedule.days)
    if schedule.monthly:
        days = "The first of each month of: " + days
    elif schedule.quarterly:
        days = "In the last week of each quarter, the first of: " + days
    elif len(schedule.days) == len(_DAYS):
        days = "Every day"
    return f"{days} at {schedule.at:%H:%M}"


async def starts_on_words(session: AsyncSession, event: StartsOn) -> str:
    if isinstance(event, FileAdded):
        return "You add a file"
    if isinstance(event, ConditionMet):
        return await _condition(session, event)
    project = None
    if event.project_id is not None:
        project = await _named(session, select(Item.title).where(Item.id == event.project_id))
    people = " or ".join(each for each in (event.who,) if each)
    if isinstance(event, NewMail):
        said = f"New mail from {people}" if people else "New mail"
        return f"{said}, from the people of {project}" if project else said
    assert isinstance(event, MeetingEnded)  # noqa: S101 - the last there is
    said = f"A meeting with {people} ends" if people else "A meeting ends"
    if event.calendar_id is not None:
        said += f", in {await _named(session, select(CalendarRow.name).where(CalendarRow.id == event.calendar_id))}"
    return f"{said}, with the people of {project}" if project else said


async def _condition(session: AsyncSession, event: ConditionMet) -> str:
    on = event.condition
    if isinstance(on, ItemStatusIs):
        title = await _named(session, select(Item.title).where(Item.id == on.item_id))
        return f"{title} is {status_word(on.status)}" if on.status else f"{title} changes"
    if isinstance(on, ReplyArrives):
        first = select(EmailRow.subject).where(
            EmailRow.connection_id == on.connection_id, EmailRow.thread_id == on.thread_id
        )
        return f"Someone answers {await _named(session, first.order_by(EmailRow.at).limit(1))}"
    title = await _named(session, select(CalendarEventRow.title).where(CalendarEventRow.id == on.event_id))
    return f"{title} {'ends' if on.kind == 'events.ended' else 'changes'}"


async def _named(session: AsyncSession, query) -> str:  # noqa: ANN001 - a select of one text
    return (await session.execute(query)).scalar_one_or_none() or "something that is gone"


def part_name(part: PartSpec) -> str:
    if isinstance(part, OwnPart):
        return part.name
    if isinstance(part, ScriptPart):
        return f"the script {part.script}"
    if isinstance(part, SkillPart):
        return f"the skill {part.skill}"
    kind = PART_KINDS.get(part.kind)
    return kind.label if kind else part.kind


def part_words(part: PartSpec) -> str:
    """Whole: what a part says is what Jess will do."""
    if not isinstance(part, OwnPart):
        settings = ", ".join(f"{name}: {value}" for name, value in part.settings.items())
        name = part_name(part)
        return f"{name[:1].upper()}{name[1:]}{f' ({settings})' if settings else ''}"
    kept = part.kept_on
    page = f". Kept {_NEW_PAGES[kept.new]} {kept.page}" if kept else ""
    return f'{part.name}: "{part.words}"{page}'


async def what_starts_it(session: AsyncSession, routine: RoutineView) -> str | None:
    """In words, when no time does."""
    on = routine.schedule.event if isinstance(routine.schedule, WhenHappens) else None
    return None if on is None else await starts_on_words(session, on)
