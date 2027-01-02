"""
A part of jobs, scripts and skills, gone through in one call (features §4b, tech §4.8), so that what works together is seen together.

The reader is told what Jess has and does already, so that what repeats it becomes nothing. It has no tool: what it says
of each thing is words for you, and typed fields that code checks.
"""

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.costs.ledger import Purpose
from jess.commands.importing.becoming import HELD, TOO_LONG, UNREAD, NewThing, Outcome, left_out
from jess.commands.importing.reading import beside
from jess.commands.importing.work import RoutineBecomes, ScriptBecomes, SkillBecomes
from jess.commands.importing.work_said import Has, WorkSaid, work_as_things, work_problem
from jess.commands.imports.versions import versions_now
from jess.commands.injection.checked import Verdict
from jess.commands.models.roles import Role
from jess.commands.routines.kinds import PART_KINDS
from jess.commands.routines.rows import list_routines
from jess.db.import_models import ImportPiece
from jess.db.library_models import LibraryFile
from jess.db.skill_models import SkillRow
from jess.db.user import require_user
from jess.library.tree import is_script, script_name

if TYPE_CHECKING:
    # The part's run uses this
    from jess.commands.importing.part_run import PartAtWork

_CHANGED = "You changed this in Jess, and it changed there too"
_GONE = "You removed the routine this became in Jess"
_TOOL_SAYS = 160
# In characters: of a job, a script or a skill, which is never read in parts
_LONGEST = 100_000


async def go_through_work(this: PartAtWork, texts: Mapping[UUID, str | None]) -> list[NewThing]:
    """All in one call: what works together is seen together."""
    readable = {each: text for each, text in texts.items() if text and len(text) <= _LONGEST}
    out = [
        left_out([each.id], TOO_LONG if texts[each.id] else UNREAD) for each in this.pieces if each.id not in readable
    ]
    return [*await _read(this, readable), *out]


async def _read(this: PartAtWork, texts: Mapping[UUID, str]) -> list[NewThing]:
    """`texts`: the words of the pieces that have some."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415
    from jess.outside.reader import Material, UncheckedError, read_several  # noqa: PLC0415

    held = this.held
    read = [each for each in this.pieces if each.id in texts]
    if not read:
        return []
    async with held.record.transaction() as session:
        user_id, was = await require_user(session), await _became(session, read)
        there, told = await _there(session)
    has = Has(frozenset(there), _tool_names(), {at: was[each.id][:2] for at, each in enumerate(read) if each.id in was})
    materials = [Material(this.found_in(each), each.path, texts[each.id]) for each in read]
    told = f"{await beside(Gate(held), this.row, this.now)}\n\n{told}{_came(has)}"
    model = await ModelCalls(held.record.database, held.client).model(user_id, Purpose(Role.RESEARCH, run_id=held.id))
    said, verdicts = await read_several(
        held,
        model,
        prompt("import-work", this.name),
        materials,
        WorkSaid,
        beside=told,
        problem=lambda answer, numbers: work_problem(answer, numbers, has),
    )
    if Verdict.UNCHECKED in verdicts:
        raise UncheckedError
    found = [] if said is None else work_as_things(said, {at: each.id for at, each in enumerate(read)}, has, this.at)
    held_back = [each.id for each, verdict in zip(read, verdicts, strict=True) if verdict is Verdict.HELD]
    async with held.record.transaction() as session:
        settled = await _settled(session, found, read, was)
    return [*settled, *(left_out([each], HELD) for each in held_back)]


def _tool_names() -> frozenset[str]:
    from jess.tools.in_scripts import for_scripts  # noqa: PLC0415 - tools use the commands

    return frozenset(each.name for each in for_scripts())


async def _there(session: AsyncSession) -> tuple[set[tuple[str, str]], str]:
    """The scripts and the skills in use, and all that Jess has and does, as the model is told it."""
    from jess.tools.in_scripts import for_scripts  # noqa: PLC0415 - as above

    scripts = {
        script_name(each.path): each.description or ""
        for each in (await session.execute(select(LibraryFile).where(LibraryFile.in_use.is_not(None)))).scalars()
        if is_script(each.path)
    }
    skills = {
        each.name: each.description or ""
        for each in (await session.execute(select(SkillRow).where(SkillRow.text.is_not(None)))).scalars()
    }
    routines = [f"- {each.name}" for each in await list_routines(session)]
    lists = {
        "The scripts there are": [f"- {each}: {says}" for each, says in sorted(scripts.items())],
        "The skills there are": [f"- {each}: {says}" for each, says in sorted(skills.items())],
        "The routines there are": routines,
        "What a routine can show by itself": [f"- {each.label}: {each.about}" for each in PART_KINDS.values()],
        "The tools a script may use": [
            f"- {each.name}: {' '.join(each.description.split())[:_TOOL_SAYS]}" for each in for_scripts()
        ],
    }
    told = [f"# {title}\n\n{chr(10).join(lines) or 'None.'}" for title, lines in lists.items()]
    return {("script", each) for each in scripts} | {("skill", each) for each in skills}, "\n\n".join(told)


async def _became(session: AsyncSession, pieces: Sequence[ImportPiece]) -> dict[UUID, tuple[str, str, bool]]:
    """Of each piece that became one in an earlier import and is another there since: its kind, its name, whether you changed it."""
    known = {each.id: (each.became_kind, each.became_ref) for each in pieces if each.became_kind and each.became_ref}
    now = await versions_now(session, [(str(kind), str(ref)) for kind, ref in known.values()])
    names: dict[tuple[str, str], str] = {}
    refs = [UUID(str(ref)) for kind, ref in known.values() if kind in {"script", "skill"}]
    for each in (await session.execute(select(LibraryFile).where(LibraryFile.id.in_(refs)))).scalars():
        names["script", str(each.id)] = script_name(each.path)
    for each in (await session.execute(select(SkillRow).where(SkillRow.id.in_(refs)))).scalars():
        names["skill", str(each.id)] = each.name
    found = {}
    for piece in pieces:
        if piece.id not in known:
            continue
        kind, ref = str(piece.became_kind), str(piece.became_ref)
        version = now.get((kind, ref))
        if kind == "routine":
            found[piece.id] = (kind, ref if version else "", version != piece.became_version)
        elif version is not None and (kind, ref) in names:
            found[piece.id] = (kind, names[kind, ref], version != piece.became_version)
    return found


def _came(has: Has) -> str:
    """Which of the texts became one of Jess's: written again, it keeps its name."""
    lines = [f"- Text {at} became the {kind} {name}" for at, (kind, name) in has.became.items() if kind != "routine"]
    return "\n\n# What came over before, and changed there since\n\n" + "\n".join(lines) if lines else ""


async def _settled(
    session: AsyncSession,
    things: Sequence[NewThing],
    pieces: Sequence[ImportPiece],
    was: Mapping[UUID, tuple[str, str, bool]],
) -> list[NewThing]:
    """What came over before is changed, and what you changed in Jess since stays, unless you say otherwise."""
    ids = {each.id for each in await list_routines(session)}
    # A job is the only text of its routine that became one
    asked, found = {each.id for each in pieces}, list[NewThing]()
    for thing in things:
        before = [was[each] for each in thing.piece_ids if each in was and each in asked]
        becomes = thing.becomes
        if isinstance(becomes, RoutineBecomes) and (one := next((b for b in before if b[0] == "routine"), None)):
            if not one[1] or UUID(one[1]) not in ids:
                found.append(left_out(thing.piece_ids, _GONE))
                continue
            becomes = becomes.model_copy(update={"same_as": UUID(one[1]), "changed_in_jess": one[2]})
        elif isinstance(becomes, ScriptBecomes | SkillBecomes) and becomes.update:
            changed = any(b[2] for b in before if b[:2] == (becomes.kind, becomes.name))
            becomes = becomes.model_copy(update={"changed_in_jess": changed})
        given: dict[str, object] = {"becomes": becomes}
        if isinstance(becomes, RoutineBecomes | ScriptBecomes | SkillBecomes) and becomes.changed_in_jess:
            given |= {"outcome": Outcome.SKIPPED, "why": _CHANGED}
        found.append(thing.model_copy(update=given))
    return found
