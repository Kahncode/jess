"""The task offered once every part is answered (features §4b): what came over, and what to stop where it came from."""

from collections import Counter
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
from jess.commands.importing.becoming import BECOMES, PartKind
from jess.commands.importing.keeping import first_space
from jess.commands.importing.moving import parts_of
from jess.commands.importing.proposing import paths_of, pieces_of, things_of
from jess.commands.imports.views import Decision, get_import
from jess.commands.items.common import OriginKind
from jess.commands.items.create import CreateItem
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.mcp.using import usable_tools
from jess.db.import_app_models import ImportApp
from jess.db.import_models import ImportPiece, ImportRow

CARD, MATTER = "imports.cleanup", "import_cleanup:"
_WITHIN = timedelta(days=7)
_LISTED, _SOURCE = 200, 60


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
    counts, places, jobs, others = Counter[str](), dict[str, None](), list[str](), 0
    for part in await parts_of(session, row.id):
        if part.kind == PartKind.JOBS:
            jobs += [each.path for each in await pieces_of(session, part.id)]
        others += part.kind in {PartKind.SCRIPTS, PartKind.SKILLS}
        if part.answer != "kept":
            continue
        kept = [each for each in await things_of(session, part.id) if each.outcome == "proposed"]
        path_of = await paths_of(session, kept)
        for each in kept:
            places |= dict.fromkeys(path_of[piece_id] for piece_id in each.piece_ids if piece_id in path_of)
            counts[BECOMES.validate_python(each.becomes).kind] += 1
    tasks, rules, notes = counts["task"], counts["rule"], counts["note"]
    pages = f"{notes} pages of notes"
    said = [f"{tasks} tasks, {rules} lines on how to work with you and {pages} came over from {row.source}, from:"]
    said += [_list(list(places))]
    message = [
        f"I moved {tasks} tasks, {rules} of my rules and {pages} to another assistant. They are from the files below.",
        "Stop reminding me of those tasks, and don't add to them. Don't delete anything.",
        _list(list(places)),
    ]
    if await _app_acts(session, row.id):
        said.append("Jess can archive or delete there what you kept: say so in the chat of this import. It asks once.")
    if jobs:
        said += [
            "These ran by themselves there, and Jess doesn't run them yet. Stop each only once it does:",
            _list(jobs),
        ]
        message.insert(2, "Keep your scheduled jobs running until I ask you to stop them, one by one.")
    if others:
        said.append("The scripts and skills there haven't come over yet: keep them.")
    return "\n\n".join([*said, "To paste there:", "\n".join(f"> {line}" for line in "\n".join(message).splitlines())])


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
