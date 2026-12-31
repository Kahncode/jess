"""The items a run is about, as its model reads them: whole, and their words from outside checked and marked."""

import json
from collections.abc import Sequence
from uuid import UUID

from jess.commands.items.read import read_item
from jess.jobs import Work
from jess.outside.gate import Gate
from jess.outside.markers import cut
from jess.tools.loaded import loaded_in, record_sources

ITEM_LENGTH = 12_000


async def tell_items(work: Work, gate: Gate, item_ids: Sequence[UUID]) -> list[str]:
    """
    Each as JSON, and a source of the run.

    Before a transaction of the caller's own: a check calls a model.
    """
    async with work.transaction() as session:
        items = [await read_item(session, each) for each in item_ids]
    said = []
    for item in items:
        loaded = loaded_in(item)
        shown = await gate.answer(item, loaded.items, loaded.whole)
        loaded.untrusted |= shown.untrusted
        async with work.transaction() as session:
            await record_sources(session, gate.held.id, loaded)
        kept = {name: each for name, each in shown.content.items() if each is not None}
        said.append(cut(json.dumps(kept, ensure_ascii=False), ITEM_LENGTH))
    return said
