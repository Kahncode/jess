"""Starting to read an app for an import, and pausing it, going on with it or stopping it (features §4b)."""

import uuid
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import NotSaidError, find_said, run_at_work
from jess.commands.from_apps.moving import go_on_reading, note_app
from jess.commands.importing import in_chat
from jess.commands.importing.moving import held
from jess.commands.importing.starting import GoingTo
from jess.commands.imports.deleting import ask_to_delete
from jess.commands.imports.folder import Dumps
from jess.commands.imports.views import ImportState
from jess.commands.layer import CommandError
from jess.commands.runs.stopping import stop_run
from jess.commands.secrets.client import SecretsClient
from jess.db.import_app_models import ImportApp
from jess.db.import_models import ImportRow
from jess.db.user import require_user

# As one you add may be named (`jess.commands.imports.adding`)
_SOURCE, _LONGEST_PART = 200, 2_000


class UnderWayError(CommandError):
    code = "under_way"

    def __init__(self) -> None:
        super().__init__("I am reading this app for an import already: pause it, go on with it or stop it")


async def start_reading(session: AsyncSession, chat_id: UUID, server_id: UUID, service: str, bring: str | None) -> UUID:
    """
    An import of its own, in this chat. `bring`: the part of it you asked for, which must be words you wrote there.

    Those words are what a script is written by, so none come from anyone else.
    """
    user_id = await require_user(session)
    Dumps.configured()
    said = None
    if bring is not None:
        run = await run_at_work(session)
        found = None if run is None else await find_said(session, run, bring)
        if found is None:
            raise NotSaidError
        said = found.sentences[:_LONGEST_PART]
    before = select(ImportRow.source, ImportRow.state).join(ImportApp, ImportApp.import_id == ImportRow.id)
    before = before.where(ImportApp.server_id == server_id).order_by(ImportRow.id.desc())
    earlier = (await session.execute(before)).all()
    if any(each.state in {ImportState.FETCHING, ImportState.READING} for each in earlier):
        raise UnderWayError
    # As it was called then, though you named the connection otherwise since: it is what it is compared by
    source = earlier[0].source if earlier else service[:_SOURCE]
    import_id, shared = uuid.uuid7(), {"user_id": user_id}
    row = {"id": import_id, "chat_id": chat_id, "source": source, "state": ImportState.FETCHING}
    await session.execute(insert(ImportRow).values(**shared, **row))
    app = {"import_id": import_id, "server_id": server_id, "bring": said}
    await session.execute(insert(ImportApp).values(**shared, **app))
    await go_on_reading(session, import_id)
    return import_id


async def read_as_asked(session: AsyncSession, client: SecretsClient, import_id: UUID, do: GoingTo) -> bool:
    """False: its app isn't being read, so what is asked is of the import itself."""
    row = await held(session, import_id)
    if row.state != ImportState.FETCHING:
        return False
    app = await session.get_one(ImportApp, import_id, populate_existing=True)
    if do in {"start", "go_on"}:
        await note_app(session, import_id, paused=False, tries=0, next_try_at=None, stuck=None, stuck_why=None)
        await go_on_reading(session, import_id)
        return True
    await note_app(session, import_id, paused=True, run_id=None)
    if app.run_id is not None:
        # What it kept stays, so going on reads only the rest
        await stop_run(session, client, app.run_id)
        await in_chat.end(session, app.run_id)
    if do == "stop":
        await ask_to_delete(session, import_id)
    return True
