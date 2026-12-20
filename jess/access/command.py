"""
`python -m jess setup-code`: a new setup code, printed on its own line, for `jess setup-code` on the host to show.

It is printed once, here, and never logged: this command configures no logging. Exit code 0 with the code, 1 when the
database can't take it, such as during an update.
"""

from typing import TextIO

from jess.access.setup_codes import create_setup_code
from jess.db.database import Database
from jess.db.pause import JessIsUpdatingError
from jess.settings import JessSettings
from shared.core.event_loop import run


async def _create(settings: JessSettings) -> str:
    database = Database(settings.database)
    try:
        async with database.transaction() as session:
            return await create_setup_code(session)
    finally:
        await database.close()


def print_setup_code(settings: JessSettings, out: TextIO, err: TextIO) -> int:
    try:
        code = run(_create(settings))
    except JessIsUpdatingError:
        err.write("Jess is updating: run this again once the update is over.\n")
        return 1
    out.write(f"{code}\n")
    out.flush()
    return 0
