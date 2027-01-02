"""A skill as its page in the Brain shows it (features §17). No model is called for it."""

from datetime import datetime

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.library.drafts import DraftKind
from jess.commands.library.files import in_files
from jess.commands.library.own_changes import LastChange, last_own_change
from jess.commands.library.used_by import RoutineNamed, routines_named
from jess.commands.library.views import PageDecided, PageVersion
from jess.commands.skills.files import skill_files
from jess.commands.skills.recorded import NoSuchSkillError, Skills, content_of, settle, shipped_of
from jess.commands.skills.relying import passed
from jess.commands.skills.text import SkillText, as_text, seen_of
from jess.commands.skills.uses import Standing, failing, is_parked, standings, went_wrong
from jess.db.skill_models import SkillRow
from jess.skills.examples import read_example
from jess.skills.written import Content, text_path

_PAST_VERSIONS = 20


class Checks(BaseModel):
    """One answer its recorded example must come to."""

    asks: str
    must_be: bool | int | str


class CheckedAgainst(BaseModel):
    """Its recorded example: what it is given, and what it must come to."""

    given: str
    answers: list[Checks]
    # None: nobody checked this version yet. It is before a routine, or anything done outside Jess, uses it
    passed: bool | None


class SkillEdit(SkillText):
    """Your change that isn't in use."""

    # In plain words
    problem: str


class SkillPage(PageDecided):
    name: str
    # None: it was added by hand and can't be used as it is
    text: SkillText | None
    # The whole file in use
    file: str | None
    # What a change is made on
    version: str
    edit: SkillEdit | None
    # It came with Jess, and whether it isn't as it came
    shipped: bool
    yours: bool
    changed_at: datetime
    uses: int
    # Those that failed, or that you corrected
    failed: int
    last_used: datetime | None
    # The last two that followed it went wrong
    failing: bool
    parked: bool
    example: CheckedAgainst | None
    routines: list[RoutineNamed]
    # The scripts it calls
    scripts: list[str]
    versions: list[PageVersion]
    # The last change Jess made to it by itself
    last_change: LastChange | None


async def skill_page(session: AsyncSession, name: str, now: datetime) -> SkillPage:
    skills = await settle(session)
    row = skills.rows.get(name)
    if row is None or (row.text is None and row.problem is None):
        raise NoSuchSkillError(name)
    standing, content = (await standings(session)).get(name, Standing()), content_of(row)
    files = skill_files(session)
    past = await in_files(lambda: files.repo.history(files.area, text_path(name), _PAST_VERSIONS))
    return SkillPage(
        name=name,
        text=None if row.text is None else as_text(name, row, content),
        file=row.text,
        version=seen_of(skills, row).digest,
        edit=_edit(skills, row),
        shipped=row.shipped_text is not None,
        yours=row.shipped_text is not None and content != shipped_of(row),
        changed_at=row.changed_at,
        uses=standing.uses,
        failed=await went_wrong(session, name),
        last_used=standing.last_used,
        failing=bool(await failing(session, row)),
        parked=is_parked(row, standing, now),
        example=await _example(session, content),
        routines=await routines_named(session, standing.routines),
        scripts=row.scripts,
        versions=[PageVersion(id=each.id, at=each.at, summary=each.summary) for each in past],
        last_change=await last_own_change(session, DraftKind.SKILL, name),
        space_id=row.space_id,
        pinned=row.pinned,
        locked=row.locked,
    )


def _edit(skills: Skills, row: SkillRow) -> SkillEdit | None:
    if row.problem is None:
        return None
    now = as_text(row.name, row, seen_of(skills, row))
    return SkillEdit.model_construct(description=now.description, body=now.body, problem=row.problem)


async def _example(session: AsyncSession, content: Content) -> CheckedAgainst | None:
    if content.example is None:
        return None
    said = read_example(content.example)
    answers = [Checks(asks=each.asks, must_be=each.is_) for each in said.answer.values()]
    return CheckedAgainst(given=said.given, answers=answers, passed=await passed(session, content.digest))
