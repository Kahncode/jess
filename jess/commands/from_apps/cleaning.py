"""
What came over, archived or deleted in the app it came from, with your yes (features §4b, tech §4.8).

One effect for all of it: one card says with which action, how many and what each is, and your yes is for those exact
uses (`Declared.uses`), each once, which `secrets` compares with what is sent. Never before the last part is answered,
and only what was kept: what isn't in Jess any more when its turn comes stays in the app.
"""

import json
from collections.abc import Sequence
from typing import Any, ClassVar, override
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.templates import Fact
from jess.commands.effects.actions import Declared, Doing, Effect, EffectFailedError, TargetState, register_effect
from jess.commands.effects.emails import FrozenData
from jess.commands.effects.limits import Limit
from jess.commands.from_apps.reading import busy_for, pause
from jess.commands.importing import in_chat
from jess.commands.imports.versions import versions_now
from jess.commands.imports.views import Decision
from jess.commands.items.common import OPEN_STATUSES, OriginKind
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.mcp.client import ToolRefusedError
from jess.commands.mcp.using import Usable, opened, read_usable
from jess.db.import_app_models import ImportApp
from jess.db.import_models import ImportPiece, ImportRow
from jess.db.item_models import Item
from shared.effect_contract import MOST_USES
from shared.mcp_contract import mcp_connection
from shared.sign_in_contract import Provider
from shared.tool_use import ToolUse, tool_action

# Of one card: you can still read it
MOST = MOST_USES
# In place of the id, in what the action is given
ID = "{id}"
_NAME, _TITLE, _TOOL_TITLE, _FACT = 120, 200, 80, 160
# In a row: then the app won't do the others either
_MOST_FAILURES = 3
_LONGEST_WAIT, _FIRST_WAIT = 60, 5


class CantCleanUpError(CommandError):
    code = "cant_clean_up"


class CameOver(FrozenData):
    piece_id: UUID
    external_id: str
    name: str


class CleanUp(Effect):
    action = "imports.clean_up_app"
    provider: ClassVar[Provider | None] = None
    # Always a card, whatever your rules say
    limit = Limit.EACH_TIME
    listed = False
    does = "clean up an app I imported from"
    happened = "It did"
    did_not = "It didn't"
    yes_label = "Do it"
    no_label = "Leave it there"
    import_id: UUID
    server_id: UUID
    space_id: UUID
    tool_id: UUID
    # As you accepted it
    service: str
    tool: str
    tool_title: str
    pin: str
    # With `{id}` where each thing's own goes, as a number when the action takes one
    arguments: dict[str, Any]
    is_number: bool
    things: tuple[CameOver, ...]

    @override
    async def read_target(self, doing: Doing) -> TargetState:
        await self._usable(doing)
        return TargetState(version=self.pin)

    async def _usable(self, doing: Doing) -> Usable:
        async with doing.work.transaction() as session:
            tool = await read_usable(session, self.tool_id)
        if tool.pin.digest() != self.pin or tool.space_id != self.space_id:
            msg = f"{tool.service} changed since I asked"
            raise EffectFailedError(msg)
        return tool

    def given_for(self, thing: CameOver) -> dict[str, Any]:
        own = int(thing.external_id) if self.is_number else thing.external_id
        return {name: _with_id(value, own) for name, value in self.arguments.items()}

    @override
    def declare(self, target: TargetState | None) -> Declared:
        return Declared(
            connection=mcp_connection(self.server_id),
            space_id=self.space_id,
            target=f"{self.tool} {self.import_id} {self.things[0].piece_id} {len(self.things)}",
            reaches_others=True,
            undoable=False,
            uses=tuple(ToolUse.of(self.tool, self.given_for(each)) for each in self.things),
        )

    @override
    def rule_action(self) -> str:
        return tool_action(self.tool)

    @override
    def title(self) -> str:
        return f"{self.tool_title[:_TOOL_TITLE]}: {_things(len(self.things))} in {self.service}"[:_TITLE]

    @override
    def facts(self, target: TargetState | None) -> list[Fact]:
        others = {name: value for name, value in self.arguments.items() if not _holds_id(value)}
        said = [Fact(label="With", value=json.dumps(others, ensure_ascii=False)[:_FACT])] if others else []
        return [
            Fact(label="Service", value=self.service),
            Fact(label="Tool", value=self.tool),
            Fact(label="How many", value=f"{_things(len(self.things))} that I brought over and you kept"),
            *said,
        ]

    @override
    def quoted(self, target: TargetState | None) -> str:
        return "\n".join(f"- {each.name} ({each.external_id})" for each in self.things)

    @override
    def for_checker(self, target: TargetState | None) -> list[Fact]:
        return self.facts(target)[:3]

    @override
    async def perform(self, doing: Doing) -> None:
        tool = await self._usable(doing)
        done = gone = failed = 0
        in_a_row, wait = 0, _FIRST_WAIT
        for each in self.things:
            if not await _still_kept(doing, each.piece_id):
                gone += 1
                continue
            busy = await self._one(doing, tool, each)
            if busy is None:
                done, in_a_row = done + 1, 0
                await _note_cleaned(doing, each.piece_id)
                continue
            failed, in_a_row = failed + 1, in_a_row + 1
            if in_a_row == _MOST_FAILURES:
                break
            if busy >= 0:
                await pause(min(busy or wait, _LONGEST_WAIT))
                wait *= 2
        said = _came_to(self, done, gone, failed)
        await _tell(doing, self.import_id, said)
        if done + gone < len(self.things):
            raise EffectFailedError(said)

    async def _one(self, doing: Doing, tool: Usable, thing: CameOver) -> int | None:
        """None: done. A yes is for one request, so a refused one isn't sent again: how long to wait, or -1 for nothing."""
        given = self.given_for(thing)
        client = doing.client.for_use(ToolUse.of(self.tool, given))
        try:
            async with opened(doing.work, client, tool) as server:
                answer = await server.use(self.tool, given)
        except ToolRefusedError:
            return -1
        if (busy := busy_for(answer)) is not None:
            return busy
        return -1 if answer.is_error else None


register_effect(CleanUp)


async def clean_up(  # noqa: PLR0913, PLR0917 - what is asked
    session: AsyncSession,
    import_id: UUID,
    usable: Sequence[Usable],
    tool: str,
    kind: str | None,
    arguments: dict[str, Any],
) -> CleanUp:
    """The effect for all that is to clean up now, `MOST` at a time. CantCleanUpError: why there is none."""
    row, app = await session.get(ImportRow, import_id), await session.get(ImportApp, import_id)
    if row is None or app is None or app.server_id is None:
        msg = "This import wasn't read from an app that is still connected"
        raise CantCleanUpError(msg)
    if row.going != "done":
        msg = "Not every part of this import is answered yet: only then can its app be cleaned up"
        raise CantCleanUpError(msg)
    kinds = sorted(each["kind"] for each in app.counts or [])
    if kind not in kinds and (kind is not None or len(kinds) > 1):
        msg = f"Say which kind of thing, as each has its own action: {', '.join(kinds)}"
        raise CantCleanUpError(msg)
    found = next(
        (each for each in usable if (each.server_id, each.name) == (app.server_id, tool) and each.pin.acts), None
    )
    if found is None:
        msg = "This app has no such action that the user turned on: import_look lists them"
        raise CantCleanUpError(msg)
    is_number = _id_is_number(found, arguments)
    things = [
        each for each in await _to_clean(session, import_id, kind) if not is_number or each.external_id.isdecimal()
    ]
    if not things:
        msg = "Nothing of it is left to clean up: only what was kept in Jess is, once"
        raise CantCleanUpError(msg)
    return CleanUp(
        import_id=import_id,
        server_id=found.server_id,
        space_id=found.space_id,
        tool_id=found.tool_id,
        service=found.service,
        tool=found.name,
        tool_title=found.pin.title,
        pin=found.pin.digest(),
        arguments=arguments,
        is_number=is_number,
        things=tuple(things[:MOST]),
    )


async def _to_clean(session: AsyncSession, import_id: UUID, kind: str | None) -> list[CameOver]:
    """Kept, still in Jess, and not cleaned up before. An id once, whatever it became."""
    piece = ImportPiece
    query = select(piece).where(piece.import_id == import_id, piece.decision == Decision.KEPT)
    query = query.where(piece.external_id.is_not(None), piece.became_kind.is_not(None), piece.cleaned_at.is_(None))
    if kind is not None:
        query = query.where(or_(piece.path == f"{kind}.json", piece.path.startswith(f"{kind}/", autoescape=True)))
    pieces = (await session.scalars(query.order_by(piece.id))).all()
    there = await versions_now(session, [(str(each.became_kind), str(each.became_ref)) for each in pieces])
    items = [UUID(each.became_ref) for each in pieces if each.became_kind == "item"]
    titles = {
        str(each.id): each.title
        for each in await session.execute(select(Item.id, Item.title).where(Item.id.in_(items)))
    }
    found: dict[str, CameOver] = {}
    for each in pieces:
        if each.external_id and (str(each.became_kind), str(each.became_ref)) in there:
            name = " ".join(titles.get(str(each.became_ref), each.path).split())[:_NAME]
            found.setdefault(each.external_id, CameOver(piece_id=each.id, external_id=each.external_id, name=name))
    return list(found.values())


def _id_is_number(tool: Usable, arguments: dict[str, Any]) -> bool:
    """Of the one argument that holds the id. CantCleanUpError: none does, or several."""
    holding = [name for name, value in arguments.items() if _holds_id(value)]
    if len(holding) != 1:
        msg = f"Give the action's arguments with {ID} once, where each thing's own id goes, alone or in a list"
        raise CantCleanUpError(msg)
    schema = tool.pin.input.get("properties", {}).get(holding[0], {})
    kind = schema.get("items", {}).get("type") if isinstance(arguments[holding[0]], list) else schema.get("type")
    return kind in {"integer", "number"}


def _holds_id(value: object) -> bool:
    return value in (ID, [ID])


def _with_id(value: Any, own: str | int) -> Any:  # noqa: ANN401 - any JSON
    return own if value == ID else [own] if value == [ID] else value


async def _still_kept(doing: Doing, piece_id: UUID) -> bool:
    async with doing.work.transaction() as session:
        piece = await session.get_one(ImportPiece, piece_id)
        if piece.decision != Decision.KEPT or piece.cleaned_at is not None:
            return False
        became = (str(piece.became_kind), str(piece.became_ref))
        return became in await versions_now(session, [became])


async def _note_cleaned(doing: Doing, piece_id: UUID) -> None:
    """At once: what was done is known, whatever stops the rest."""
    async with doing.work.transaction() as session:
        await session.execute(update(ImportPiece).where(ImportPiece.id == piece_id).values(cleaned_at=func.now()))


def _came_to(effect: CleanUp, done: int, gone: int, failed: int) -> str:
    of = len(effect.things)
    said = [f"{effect.tool_title[:_TOOL_TITLE]} in {effect.service}: done for {done} of {_things(of)}."]
    if gone:
        said.append(f"I left {gone} alone, as you no longer have them in Jess.")
    if failed:
        said.append(f"{effect.service} refused {failed}.")
    if (rest := of - done - gone - failed) > 0:
        said.append(f"I stopped there, and left the other {rest} as they were.")
    return " ".join(said)


async def _tell(doing: Doing, import_id: UUID, said: str) -> None:
    async with doing.work.transaction() as session:
        chat_id, run_id = await in_chat.hold(session, import_id), await in_chat.last_run(session, import_id)
        if chat_id is not None and run_id is not None:
            await in_chat.say(session, chat_id, run_id, said)
        piece = ImportPiece
        waits = or_(piece.decision.is_(None), piece.decision == Decision.KEPT)
        left = select(piece.id).where(piece.import_id == import_id, waits, piece.cleaned_at.is_(None))
        if (await session.scalar(left.where(piece.left_out.is_(False)).limit(1))) is not None:
            return
        # Nothing is left there of what the task to clean up is about
        task = select(Item.id).where(Item.origin_kind == OriginKind.IMPORT, Item.origin_ref == import_id)
        for each in (await session.scalars(task.where(Item.status.in_(OPEN_STATUSES)))).all():
            await execute(session, Complete(item_id=each), actor=Actor.JESS)


def _things(count: int) -> str:
    return "1 thing" if count == 1 else f"{count} things"
