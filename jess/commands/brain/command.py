"""`python -m jess brain-search QUERY`: the pages that answer it, as the app finds them. Exit code 1 without a brain."""

from typing import TextIO

from jess.commands.brain.files import BrainUnavailableError
from jess.commands.brain.index import BrainIndex
from jess.commands.brain.recorded import files_in
from jess.commands.brain.search import SearchView, search_brain
from jess.settings import JessSettings
from shared.core.event_loop import run

_LIMIT = 10


def print_search(settings: JessSettings, query: str, out: TextIO, err: TextIO) -> int:
    async def search() -> SearchView:
        index = BrainIndex(settings.brain)
        try:
            return await search_brain(files_in(settings.data.root), index, query, _LIMIT)
        finally:
            await index.close()

    try:
        found = run(search())
    except BrainUnavailableError as error:
        err.write(f"{error}\n")
        return 1
    out.write(f"{found.model_dump_json()}\n")
    out.flush()
    return 0
