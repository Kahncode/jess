"""
What came over, archived or deleted in the app it came from, with your yes (features §4b, tech §4.8).

One effect for all of it: one card says with which action, how many and what each is, and your yes is for those exact
uses (`Declared.uses`), each once, which `secrets` compares with what is sent. Never before the last part is answered,
and only what was kept: what isn't in Jess any more when its turn comes stays in the app.
"""

import json
from dataclasses import dataclass
from typing import Any, ClassVar, override
from uuid import UUID

from sqlalchemy import func, or_, select, update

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
from jess.commands.layer import Actor, execute
from jess.commands.mcp.client import ToolRefusedError
from jess.commands.mcp.using import Usable, opened, read_usable
from jess.db.fencing import RunStoppedError
from jess.db.import_models import ImportPiece
from jess.db.item_models import Item
from shared.mcp_contract import mcp_connection
from shared.sign_in_contract import Provider
from shared.tool_use import ToolUse, tool_action

# In place of the id, in what the action is given
ID = "{id}"
_TITLE, _TOOL_TITLE, _FACT = 200, 80, 160
# In a row: then the app won't do the others either
_MOST_FAILURES = 3
_LONGEST_WAIT, _FIRST_WAIT = 60, 5


class CameOver(FrozenData):
    piece_id: UUID
    external_id: str
    name: str


@dataclass
class _Tally:
    done: int = 0
    gone: int = 0
    refused: int = 0
    # One was asked for, and its answer didn't come
    unsure: bool = False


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
        others = {name: value for name, value in self.arguments.items() if not holds_id(value)}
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
        tool, tally = await self._usable(doing), _Tally()
        try:
            await self._each(doing, tool, tally)
        except RunStoppedError:
            raise
        except Exception:
            # Nobody knows how that one ended, but what was done before it is known
            await _tell(doing, self.import_id, _came_to(self, tally))
            raise
        said = _came_to(self, tally)
        await _tell(doing, self.import_id, said)
        if tally.done + tally.gone < len(self.things):
            raise EffectFailedError(said)

    async def _each(self, doing: Doing, tool: Usable, tally: _Tally) -> None:
        in_a_row, wait = 0, _FIRST_WAIT
        for each in self.things:
            if not await _still_kept(doing, each.piece_id):
                tally.gone += 1
                continue
            busy = await self._one(doing, tool, each, tally)
            if busy is None:
                tally.done, in_a_row = tally.done + 1, 0
                await _note_cleaned(doing, each.piece_id)
                continue
            tally.refused, in_a_row = tally.refused + 1, in_a_row + 1
            if in_a_row == _MOST_FAILURES:
                break
            if busy >= 0:
                await pause(min(busy or wait, _LONGEST_WAIT))
                wait *= 2

    async def _one(self, doing: Doing, tool: Usable, thing: CameOver, tally: _Tally) -> int | None:
        """None: done. A yes is for one request, so a refused one isn't sent again: how long to wait, or -1 for nothing."""
        given = self.given_for(thing)
        client = doing.client.for_use(ToolUse.of(self.tool, given))
        try:
            async with opened(doing.work, client, tool) as server:
                tally.unsure = True
                answer = await server.use(self.tool, given)
                tally.unsure = False
        except ToolRefusedError:
            tally.unsure = False
            return -1
        if (busy := busy_for(answer)) is not None:
            return busy
        return -1 if answer.is_error else None


register_effect(CleanUp)


def holds_id(value: object) -> bool:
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


def _came_to(effect: CleanUp, tally: _Tally) -> str:
    of = len(effect.things)
    said = [f"{effect.tool_title[:_TOOL_TITLE]} in {effect.service}: done for {tally.done} of {_things(of)}."]
    if tally.gone:
        said.append(f"I left {tally.gone} alone, as you no longer have them in Jess.")
    if tally.refused:
        said.append(f"{effect.service} refused {tally.refused}.")
    if tally.unsure:
        said.append("One more may have been done: its answer didn't come.")
    if (rest := of - tally.done - tally.gone - tally.refused - tally.unsure) > 0:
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
