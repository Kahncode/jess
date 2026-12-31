"""What Jess reads to look back: what was said and done, whole what it followed, and the names of the rest."""

from collections.abc import Sequence
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.library.recorded import Library
from jess.commands.library.recorded import settle as settle_library
from jess.commands.skills.recorded import settle as settle_skills
from jess.db.chat_models import Message
from jess.db.library_models import LibraryFile
from jess.db.run_models import ToolCall
from jess.db.skill_models import SkillUse
from jess.db.time_models import Run
from jess.library.tree import is_script, script_name, script_path, test_of
from jess.skills.written import Content

_MOST_SAID, _MOST_STEPS, _MOST_USED = 20, 60, 6
_SAID_LENGTH, _STEP_LENGTH = 3_000, 300


class Said(BaseModel):
    """`untrusted`: a reply of a run that had read someone else's words."""

    who: str
    text: str
    untrusted: bool


class Step(BaseModel):
    tool: str
    # done, refused or failed
    came_of_it: str
    said: str
    untrusted: bool


class Used(BaseModel):
    """One it followed or ran, whole: the only ones there are that a lesson may change."""

    kind: str
    name: str
    text: str
    # Of a script
    tests: str = ""


class Work(BaseModel):
    said: list[Said]
    steps: list[Step]
    used: list[Used]
    # The others, by name, with what each does
    others: list[str]


class Did(BaseModel):
    said: list[Said]
    steps: list[Step]


async def read_run(session: AsyncSession, run_id: UUID) -> Did:
    """What each tool was given is whole: a script goes on from where it was only when it is given the same."""
    tainted = {run_id: (await session.execute(select(Run.tainted).where(Run.id == run_id))).scalar_one()}
    return Did(said=await _said(session, [run_id], tainted), steps=await _steps(session, [run_id], tainted, None))


async def read_work(session: AsyncSession, runs: Sequence[UUID]) -> tuple[Work, Library, dict[str, Content]]:
    """The library and the skills as they were read, so a change is made on nothing else."""
    tainted = {
        each.id: each.tainted for each in await session.execute(select(Run.id, Run.tainted).where(Run.id.in_(runs)))
    }
    library = await settle_library(session)
    skills = await settle_skills(session)
    followed = set((await session.execute(select(SkillUse.skill).where(SkillUse.run_id.in_(runs)))).scalars())
    ran = select(Run.script).where(Run.parent_run_id.in_(runs), Run.script.is_not(None))
    scripts = {str(each) for each in (await session.execute(ran)).scalars()}
    used = [
        Used(kind="skill", name=name, text=text)
        for name in sorted(followed)
        if name in skills.rows and (text := skills.in_use(name).text) is not None
    ]
    used += [_script(name, library) for name in sorted(scripts) if script_path(name) in library.in_use]
    used = used[:_MOST_USED]
    shown = {(each.kind, each.name) for each in used}
    others = [
        f"skill {name}: {row.description}"
        for name, row in sorted(skills.rows.items())
        if row.text is not None and ("skill", name) not in shown
    ]
    said = await session.execute(select(LibraryFile.path, LibraryFile.description).order_by(LibraryFile.path))
    others += [
        f"script {script_name(path)}: {does}"
        for path, does in said
        if is_script(path) and path in library.in_use and ("script", script_name(path)) not in shown
    ]
    work = Work(
        said=await _said(session, runs, tainted), steps=await _steps(session, runs, tainted), used=used, others=others
    )
    return work, library, {each.name: skills.in_use(each.name) for each in used if each.kind == "skill"}


def _script(name: str, library: Library) -> Used:
    path = script_path(name)
    tests = library.in_use.get(test_of(path), b"").decode()
    return Used(kind="script", name=name, text=library.in_use[path].decode(), tests=tests)


async def _said(session: AsyncSession, runs: Sequence[UUID], tainted: dict[UUID, bool]) -> list[Said]:
    """The chat's last messages; outside one, what the run gave."""
    query = select(Message).where(Message.run_id.in_(runs)).order_by(Message.id.desc()).limit(_MOST_SAID)
    messages = list((await session.execute(query)).scalars())[::-1]
    if messages:
        return [
            Said(
                who="the user" if each.author == "you" else "you",
                text=each.text[-_SAID_LENGTH:],
                untrusted=bool(each.run_id and tainted.get(each.run_id)),
            )
            for each in messages
        ]
    gave = (await session.execute(select(Run.output, Run.tainted).where(Run.id.in_(runs)))).all()
    return [Said(who="you", text=(output or "")[-_SAID_LENGTH:], untrusted=outside) for output, outside in gave]


async def _steps(
    session: AsyncSession, runs: Sequence[UUID], tainted: dict[UUID, bool], length: int | None = _STEP_LENGTH
) -> list[Step]:
    query = select(ToolCall).where(ToolCall.run_id.in_(runs)).order_by(ToolCall.id.desc()).limit(_MOST_STEPS)
    return [
        Step(
            tool=each.tool,
            came_of_it=each.status,
            said=f"{each.arguments} {each.result or each.refusal or ''}"[:length],
            untrusted=tainted.get(each.run_id, True),
        )
        for each in list((await session.execute(query)).scalars())[::-1]
    ]
