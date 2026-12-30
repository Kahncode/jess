"""
The tools on imports (features §4b, tech §1.3): two that read a dump, for the run that groups it alone, and two of a chat.

Those that read reach the one import of their run, and no network. All they give is someone else's words. Those of a chat
give code's words and the name the user gave the source: none of what is in the dump.
"""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.importing.looking import to_group
from jess.commands.importing.moving import parts_of
from jess.commands.importing.starting import GoingTo, NotGoingError, StopImport, go_as_asked
from jess.commands.importing.tree import PAGE, Tree
from jess.commands.imports.content import texts_of
from jess.commands.imports.views import ImportView, list_imports
from jess.commands.imports.words import PieceWords
from jess.commands.layer import CommandError
from jess.db.import_models import ImportRow
from jess.db.time_models import Run
from jess.outside.sources import Whose, declare
from jess.tools.asking import NoArguments
from jess.tools.registry import CHAT_ONLY, IMPORTERS, Call, Result, tool

_READ_AT_ONCE, _ROWS, _LONGEST = 8, 5, 5_000
_Ref = Annotated[str, StringConstraints(pattern=r"^[DFT]\d{1,9}$")]
_After = Annotated[int, Field(ge=0)]


class UnknownNameError(CommandError):
    code = "unknown_name"

    def __init__(self, ref: str) -> None:
        super().__init__(f"Nothing in this import is named {ref}, or not of that kind")


class ListWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # A folder's
    folder: _Ref
    # How many of it you have already
    after: _After = 0


class ReadWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Of files and tables
    names: Annotated[list[_Ref], Field(min_length=1, max_length=_READ_AT_ONCE)]
    # Of a table: how many of its rows to pass over
    after: _After = 0


class PiecesListed(BaseModel):
    # One line for each, under the name of the folder
    listed: PieceWords
    more: bool


class PiecesRead(BaseModel):
    # The start of each file, and a few rows of each table
    read: list[PieceWords]


class ImportNow(BaseModel):
    import_id: UUID
    # As the user calls it
    source: str
    # Reading what they sent: `uploading`, `reading`, `ready` or `failed`
    state: str
    # Going through it: null when it wasn't started, else `grouping`, `parts`, `paused`, `stopped` or `done`
    going: str | None
    # Why it is stuck, or couldn't be read
    why: str | None
    parts: int
    answered: int
    # The cards about it in the Inbox
    waiting_for_the_user: int


class ImportsNow(BaseModel):
    imports: list[ImportNow]


class GoWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    import_id: UUID
    # `stop` is for good, and its cards go: only when the user says so
    do: GoingTo


declare(PieceWords, Whose.ROW)
declare(PiecesListed, Whose.YOURS)
declare(PiecesRead, Whose.YOURS)
declare(ImportNow, Whose.YOURS)
declare(ImportsNow, Whose.YOURS)


async def _tree(call: Call) -> tuple[UUID, Tree]:
    async with call.transaction() as session:
        query = select(ImportRow.id).where(ImportRow.go_run_id == call.held.id)
        if (import_id := (await session.execute(query)).scalar_one_or_none()) is None:
            raise NotGoingError
        return import_id, Tree(await to_group(session, import_id))


@tool(
    "import_list",
    "List what is in a folder of the import, 200 at a time, each with its short name.",
    ListWanted,
    given_to=IMPORTERS,
    answers=PiecesListed,
)
async def list_folder(call: Call, wanted: ListWanted) -> Result:
    import_id, tree = await _tree(call)
    if (node := tree.nodes.get(wanted.folder)) is None or not node.is_folder:
        raise UnknownNameError(wanted.folder)
    lines = "\n".join(tree.listed(node.ref, wanted.after)) or "Nothing more"
    words = PieceWords(import_id=import_id, path=node.path, text=lines)
    more = len(node.under) > wanted.after + PAGE
    return Result(f"Listed {node.ref}", PiecesListed(listed=words, more=more))


@tool(
    "import_read",
    "Read the start of files of the import, or five rows of a table, by their short names. `after`: rows to pass over.",
    ReadWanted,
    given_to=IMPORTERS,
    answers=PiecesRead,
)
async def read(call: Call, wanted: ReadWanted) -> Result:
    import_id, tree = await _tree(call)
    said = []
    for ref in dict.fromkeys(wanted.names):
        if (node := tree.nodes.get(ref)) is None or node.is_folder:
            raise UnknownNameError(ref)
        pieces = node.pieces[wanted.after : wanted.after + _ROWS] if node.is_table else node.pieces
        texts = await texts_of(import_id, pieces)
        shown = "\n".join(text for each in pieces if (text := texts[each.id]))[:_LONGEST]
        said.append(PieceWords(import_id=import_id, path=f"{ref}: {node.path}", text=shown or "No words I can read"))
    return Result(f"Read {len(said)} of the import", PiecesRead(read=said))


async def _of_chat(call: Call, session: AsyncSession) -> list[ImportView]:
    query = select(Run.works_for_id).where(Run.id == call.held.id)
    if (chat_id := (await session.execute(query)).scalar_one_or_none()) is None:
        return []
    return await list_imports(session, chat_id)


async def _now(session: AsyncSession, view: ImportView) -> ImportNow:
    parts = await parts_of(session, view.id)
    return ImportNow(
        import_id=view.id,
        source=view.source,
        state=view.state,
        going=view.going,
        why=view.why or view.stuck_why,
        parts=len(parts),
        answered=sum(each.answer is not None for each in parts),
        waiting_for_the_user=sum(each.state == "asked" and each.answer is None for each in parts),
    )


@tool(
    "import_look",
    "See where the imports of this chat are: what the user brought here from another assistant or app, how far it was"
    " gone through, and what stopped it.",
    NoArguments,
    given_to=CHAT_ONLY,
    answers=ImportsNow,
)
async def look(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        found = [await _now(session, each) for each in await _of_chat(call, session)]
    return Result(f"Looked at {len(found)} imports", ImportsNow(imports=found))


@tool(
    "import_go",
    "Start going through an import of this chat, pause it, go on with it, or stop it for good. It is gone through in the"
    " background, a part at a time, and each part is a card in the user's Inbox: end your reply without waiting. Read the"
    " skill `import` first.",
    GoWanted,
    given_to=CHAT_ONLY,
    answers=ImportsNow,
    commands=(StopImport,),
)
async def go(call: Call, wanted: GoWanted) -> Result:
    async with call.transaction() as session:
        if wanted.import_id not in {each.id for each in await _of_chat(call, session)}:
            raise NotGoingError
        await go_as_asked(session, call.held.client, wanted.import_id, wanted.do)
        view = next(each for each in await _of_chat(call, session) if each.id == wanted.import_id)
        now = await _now(session, view)
    return Result(f"{wanted.do.replace('_', ' ').capitalize()}: {view.source}", ImportsNow(imports=[now]))
