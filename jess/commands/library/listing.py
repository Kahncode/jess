"""Which scripts there are, found by words, the index that conversations start with, and what became of their runs."""

import ast
import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.chat_models import ChatItem
from jess.db.library_models import LibraryFile
from jess.db.models import Item
from jess.db.routine_models import MadeRoutine, RoutinePart
from jess.db.time_models import Run
from jess.library.graph import parsed
from jess.library.tree import SHARED, Tree, is_module, is_script, is_test, script_name

# Characters: about 40 scripts. The others are found with a search
INDEX_MAX = 4_000
_HEAD = (
    "# Your scripts\n\nCode you wrote before, tested: use one rather than working it out again. scripts_read says what it"
    " takes, scripts_run runs it, and scripts_find finds one by words.\n"
)
_WORD = re.compile(r"[^\W\d_]{3,}")


class ScriptFound(BaseModel):
    """A script, or a shared module, whose functions scripts are written with."""

    path: str
    # Of a script: what scripts_run calls it
    name: str | None
    description: str
    takes: dict[str, Any] | None = None
    gives: dict[str, Any] | None = None
    # Of a shared module: what it offers, as "read_date(text: str) -> date"
    offers: list[str] = []
    # Of a script: the user's hosts it waits for, on a card or as they said no. It isn't in use until they allow them
    waits_for: list[str] = []
    # The one space it is for
    space_id: UUID | None = None
    # Of a script: only the user changes it
    locked: bool = False
    ran: int = 0
    failed: int = 0
    # The routines with a part that runs it, by name
    routines: list[str] = []
    # The user changed it by hand, and that didn't pass its checks: the version before is used
    edit_not_in_use: str | None = None


@dataclass(frozen=True)
class Runs:
    ran: int = 0
    failed: int = 0


async def _runs(session: AsyncSession) -> dict[str, Runs]:
    failed = func.count().filter(Run.result == "failed")
    query = select(Run.script, func.count(), failed).where(Run.script.is_not(None)).group_by(Run.script)
    return {str(name): Runs(ran, failures) for name, ran, failures in (await session.execute(query)).all()}


async def ran_of(session: AsyncSession, name: str) -> Runs:
    return (await _runs(session)).get(name, Runs())


def is_for(space_id: UUID | None, spaces: Collection[UUID]) -> bool:
    """Whether what is limited to that space may serve a run about things of these."""
    return space_id is None or space_id in spaces


async def spaces_of(session: AsyncSession, *, item_id: UUID | None, chat_id: UUID | None) -> set[UUID]:
    """Those of what a run is about: its item, or the items of its chat."""
    of_chat = select(ChatItem.item_id).where(ChatItem.chat_id == chat_id)
    query = select(Item.space_id).where(or_(Item.id == item_id, Item.id.in_(of_chat)))
    return {each for each in (await session.execute(query)).scalars() if each is not None}


async def list_modules(session: AsyncSession, tree: Tree, spaces: Collection[UUID]) -> list[ScriptFound]:
    """The scripts and the shared modules in use, by their paths, but those of another space."""
    rows = {row.path: row for row in (await session.execute(select(LibraryFile))).scalars()}
    runs, found, routines = await _runs(session), list[ScriptFound](), await _routines(session)
    for path in sorted(tree):
        if not is_module(path) or is_test(path) or (row := rows.get(path)) is None or not is_for(row.space_id, spaces):
            continue
        name = script_name(path) if is_script(path) else None
        did = runs.get(name or "", Runs())
        about = {"description": row.description or "", "takes": row.takes, "gives": row.gives, "space_id": row.space_id}
        about |= {"locked": row.locked}
        offers = [] if name else offered(tree[path])
        found.append(
            ScriptFound(path=path, name=name, **about, offers=offers, ran=did.ran, failed=did.failed)
            .model_copy(update={"edit_not_in_use": row.problem, "routines": routines.get(name or "", [])})
        )  # fmt: skip
    return found


def shared_offers(tree: Tree) -> list[str]:
    """What each shared module offers, one a line, for whoever writes a script."""
    shared = [path for path in sorted(tree) if path.startswith(SHARED) and not is_test(path)]
    return [f"- {path}: {'; '.join(said)}" for path in shared if (said := offered(tree[path]))]


async def _routines(session: AsyncSession) -> dict[str, list[str]]:
    query = (
        select(RoutinePart.script, MadeRoutine.name)
        .join(MadeRoutine, MadeRoutine.id == RoutinePart.routine_id)
        .where(RoutinePart.script.is_not(None))
        .distinct()
        .order_by(MadeRoutine.name)
    )
    found: dict[str, list[str]] = {}
    for script, name in (await session.execute(query)).all():
        found.setdefault(script or "", []).append(name)
    return found


def offered(content: bytes) -> list[str]:
    """The functions and classes of a module, as another imports them."""
    code = parsed(content)
    found: list[str] = []
    for each in code.body if code is not None else ():
        if isinstance(each, ast.FunctionDef | ast.AsyncFunctionDef) and not each.name.startswith("_"):
            gives = f" -> {ast.unparse(each.returns)}" if each.returns else ""
            found.append(f"{each.name}({ast.unparse(each.args)}){gives}")
        elif isinstance(each, ast.ClassDef) and not each.name.startswith("_"):
            found.append(each.name)
    return found


def nearest(modules: Iterable[ScriptFound], words: str, limit: int) -> list[ScriptFound]:
    """Those that share the most words with these, in what they are named, do, take and give."""
    asked = words_in(words)
    scored = [(len(asked & words_in(_about(each))), each) for each in modules]
    ranked = sorted((pair for pair in scored if pair[0]), key=lambda pair: (-pair[0], pair[1].path))
    return [each for _, each in ranked[:limit]]


def _about(module: ScriptFound) -> str:
    fields = [name for schema in (module.takes, module.gives) for name in (schema or {}).get("properties", {})]
    return " ".join([module.path.rpartition("/")[2], module.description, *fields, *module.offers])


def words_in(text: str) -> set[str]:
    """Without the end of a plural, which is all that sets two of them apart most often."""
    return {each.lower().removesuffix("s") for each in _WORD.findall(text.replace("_", " "))}


async def script_index(session: AsyncSession, spaces: Collection[UUID]) -> str | None:
    """
    The scripts by name with what each does, for the stable part of a prompt. None: there are none.

    When they are too many, those you pinned are in it, then those that ran the most.
    """
    query = select(LibraryFile).where(LibraryFile.in_use.is_not(None))
    # Those that watch hold words of what they watch, and are no use to a conversation
    rows = (await session.execute(query.where(LibraryFile.path.not_like("library/scripts/watch\\_%")))).scalars()
    rows = [row for row in rows if is_script(row.path)]
    runs = await _runs(session)
    lines = {
        (name := script_name(row.path)): f"- {name}: {row.description}" for row in rows if is_for(row.space_id, spaces)
    }
    if not lines:
        return None
    left, kept = INDEX_MAX - len(_HEAD) - 40, list[str]()
    pinned = {script_name(row.path) for row in rows if row.pinned}
    for name in sorted(lines, key=lambda each: (each not in pinned, -runs.get(each, Runs()).ran, each)):
        if (left := left - len(lines[name]) - 1) < 0:
            break
        kept.append(name)
    more = [f"And {len(lines) - len(kept)} more."] if len(kept) < len(lines) else []
    return "\n".join([_HEAD, *(lines[name] for name in sorted(kept)), *more])
