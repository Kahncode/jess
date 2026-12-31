"""The task offered once every part is answered (features §4b): what came over, and what to stop where it came from."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Self, override
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import ImportBeside
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import DecisionView, database_now
from jess.commands.importing.becoming import BECOMES, Outcome, PartKind
from jess.commands.importing.keeping import first_space
from jess.commands.importing.moving import parts_of
from jess.commands.importing.proposing import paths_of, things_of
from jess.commands.importing.work import RoutineBecomes
from jess.commands.imports.views import Decision, get_import
from jess.commands.items.body import SaveBody
from jess.commands.items.common import OPEN_STATUSES, OriginKind
from jess.commands.items.create import CreateItem
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.mcp.using import usable_tools
from jess.commands.routines.rows import list_routines
from jess.db.import_app_models import ImportApp
from jess.db.import_models import ImportPiece, ImportRow
from jess.db.item_models import BodyRevision, Item

CARD, MATTER = "imports.cleanup", "import_cleanup:"
_WITHIN = timedelta(days=7)
_LISTED, _SOURCE, _PLACES = 200, 60, 3
_CAME = {
    "task": "tasks",
    "rule": "lines on how to work with you",
    "reminder": "reminders",
    "routine": "routines",
    "script": "scripts",
    "skill": "skills",
}


async def offer(session: AsyncSession, row: ImportRow) -> None:
    """Once for an import, and only when something came over."""
    if not any(each.answer == "kept" for each in await parts_of(session, row.id)):
        return
    payload = ConfirmPayload(
        title=f"Add a task to clean up {row.source[:_SOURCE]}?", yes_label="Add it", no_label="No need"
    )
    card = RaiseDecision(
        kind=CARD,
        matter_key=f"{MATTER}{row.id}",
        payload=payload,
        decide_by=await database_now(session) + _WITHIN,
    )
    await execute(session, card, actor=Actor.JESS)


class AddCleanup(Command[None]):
    command = "imports.clean_up"
    only_yours = True
    import_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await get_import(session, self.import_id)
        new = CreateItem(
            title=f"Clean up {row.source[:_SOURCE]}",
            body=await _notes(session, row),
            space_id=await first_space(session),
            origin_kind=OriginKind.IMPORT,
            origin_ref=row.id,
            # The names in its notes are those of the dump
            tainted=True,
        )
        await new.apply(session)
        return Done(f"Added a task to clean up {row.source}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_asked  # noqa: PLC0415 - examples use the commands

        return cls(import_id=(await example_asked(session)).import_id)


async def _notes(session: AsyncSession, row: ImportRow) -> str:
    """In code's words, with the names of the dump."""
    kinds, places, waits = Counter[str](), dict[str, None](), False
    for part in await parts_of(session, row.id):
        waits |= part.kind == PartKind.NOTES
        if part.answer != "kept":
            continue
        kept = [each for each in await things_of(session, part.id) if each.outcome == Outcome.PROPOSED]
        path_of = await paths_of(session, kept)
        for each in kept:
            places |= dict.fromkeys(path_of[piece_id] for piece_id in each.piece_ids if piece_id in path_of)
            kinds[BECOMES.validate_python(each.becomes).kind] += 1
    came = [f"{kinds[each]} {words}" for each, words in _CAME.items() if kinds[each]]
    jobs = await _old_jobs(session, row)
    ours, theirs = [each.line for each in jobs if each.is_on], [each.name for each in jobs if not each.is_on]
    said = [f"These came over from {row.source}: {', '.join(came)}. They are from:", _list(list(places)), *ours]
    message = [
        "I moved to another assistant what I had in the files below.",
        "Stop reminding me of those tasks, and don't add to them. Don't delete anything.",
        _list(list(places)),
    ]
    if await _app_acts(session, row.id):
        said.append("Jess can archive or delete there what you kept: say so in the chat of this import. It asks once.")
    if theirs:
        said += ["Jess doesn't run these yet. Stop each there only once it does:", _list(theirs)]
        message.insert(2, "Keep your scheduled jobs running until I ask you to stop them, one by one.")
    if ours:
        message.append("Stop these scheduled jobs:\n" + _list([each.name for each in jobs if each.is_on]))
    if waits:
        said.append("The notes there haven't come over yet: keep them.")
    return "\n\n".join([*said, "To paste there:", "\n".join(f"> {line}" for line in "\n".join(message).splitlines())])


@dataclass(frozen=True)
class _OldJob:
    # The routine it became, and where it was there
    name: str
    is_on: bool

    @property
    def line(self) -> str:
        return f"Jess runs {self.name} now. Stop it there."


async def _old_jobs(session: AsyncSession, row: ImportRow) -> list[_OldJob]:
    is_on = {each.id: each.is_on for each in await list_routines(session)}
    found = list[_OldJob]()
    for part in await parts_of(session, row.id):
        if part.answer != "kept" or part.kind != PartKind.WORK:
            continue
        for thing in await things_of(session, part.id):
            becomes = BECOMES.validate_python(thing.becomes) if thing.outcome == Outcome.PROPOSED else None
            # One you removed since is yours to decide on
            if isinstance(becomes, RoutineBecomes) and becomes.same_as and becomes.same_as in is_on:
                place = await _place(session, thing.piece_ids)
                found.append(_OldJob(f"{becomes.name} ({place})", is_on[becomes.same_as]))
    return found


async def _place(session: AsyncSession, piece_ids: Sequence[UUID]) -> str:
    query = select(ImportPiece).where(ImportPiece.id.in_(piece_ids)).order_by(ImportPiece.id)
    named = [
        each.path if each.row_number is None else f"{each.path}, number {each.row_number}"
        for each in (await session.execute(query)).scalars()
    ]
    return "; ".join(named[:_PLACES])


async def keep_up(session: AsyncSession, row: ImportRow) -> None:
    """Add to the open task the old job of each routine turned on since it was made. Once: you may take a line out."""
    query = select(Item).where(
        Item.origin_kind == OriginKind.IMPORT, Item.origin_ref == row.id, Item.status.in_(OPEN_STATUSES)
    )
    if (item := (await session.execute(query)).scalar_one_or_none()) is None:
        return
    bodies = select(BodyRevision.body).where(BodyRevision.item_id == item.id)
    said = "\n".join([item.body, *(await session.execute(bodies)).scalars()])
    if new := [each.line for each in await _old_jobs(session, row) if each.is_on and each.line not in said]:
        body = "\n\n".join([item.body, *new])
        save = SaveBody(item_id=item.id, body=body, base_revision_id=item.body_revision_id)
        await execute(session, save, actor=Actor.JESS)


async def _app_acts(session: AsyncSession, import_id: UUID) -> bool:
    """It came from an app you connected, that has an action you turned on."""
    app = await session.get(ImportApp, import_id)
    if app is None or app.server_id is None:
        return False
    return any(each.server_id == app.server_id and each.pin.acts for each in await usable_tools(session))


def _list(names: list[str]) -> str:
    more = [f"- and {len(names) - _LISTED} more"] if len(names) > _LISTED else []
    return "\n".join([*(f"- {each}" for each in names[:_LISTED]), *more])


class CleanupCard(DecisionKind):
    name = CARD
    template = Template.CONFIRM
    stays = True

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        yes = isinstance(answer, ConfirmAnswer) and answer.confirmed
        return AddCleanup(import_id=UUID(card.matter_key.removeprefix(MATTER))) if yes else None

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> ImportBeside:
        row = await get_import(session, UUID(card.matter_key.removeprefix(MATTER)))
        query = select(func.count()).where(ImportPiece.import_id == row.id, ImportPiece.decision == Decision.KEPT)
        kept = (await session.execute(query)).scalar_one()
        return ImportBeside(import_id=row.id, source=row.source, kept=kept)


register_kind(CleanupCard())
