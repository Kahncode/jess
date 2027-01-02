"""Nothing waits for itself, through what blocks it or what it is in, by a link or by a move (features §3)."""

from uuid import UUID

import pytest

from jess.commands import Command
from jess.commands.items.circles import BlocksLoopError, BlocksWhatIsInItError
from jess.commands.items.lifecycle import Complete
from jess.commands.items.links import Link, LinkKind
from jess.commands.items.structure import ChangeParent, MoveToSpace
from jess.db.database import Database
from tests.items import item, run, space


@pytest.mark.parametrize(
    ("there", "last", "chain"),
    [
        # Each: what blocks what, then the change that would close the circle. A, Venue and Sub's Deep are in Party
        (["B>Party"], "A>B", ["A in", "Party", "B"]),
        (["Party>X"], "X>A", ["X", "Party", "A"]),
        (["B>Party"], "Deep>B", ["Deep in", "Sub in", "Party", "B"]),
        # A project that waits for what is in it holds nothing else in it
        (["Venue>Party"], "A>Venue", None),
        (["Venue>Party", "A>Venue"], "Venue into nothing", ["Venue", "A in", "Party"]),
        (["Venue>Party", "A>Venue"], "Venue to Home", ["Venue", "A in", "Party"]),
        (["B>Party", "X>B"], "X into Party", ["X in", "Party", "B"]),
        (["Party>X"], "X into Party", "in it"),
        (["Party>Under"], "X into Sub", "in it"),
        (["Done>Party", "X>Done"], "X into Party", None),
        (["B>Party"], "X into Party", None),
    ],
)
async def test_nothing_waits_for_itself_through_what_it_is_in(
    database: Database, user_id: UUID, there: list[str], last: str, chain: list[str] | str | None
) -> None:
    async with database.transaction(user_id=user_id) as session:
        work, home = await space(session, "Work"), await space(session, "Home")
        ids = {each: (await item(session, each, space_id=work)).id for each in ("Party", "B", "X", "Done")}
        for title, parent in (("A", "Party"), ("Venue", "Party"), ("Sub", "Party"), ("Deep", "Sub"), ("Under", "X")):
            ids[title] = (await item(session, title, parent_id=ids[parent])).id
        await run(session, Complete(item_id=ids["Done"]))

        def change(said: str) -> Command:
            if ">" in said:
                blocker, blocked = said.split(">")
                return Link(kind=LinkKind.BLOCKS, from_item_id=ids[blocker], to_item_id=ids[blocked])
            moved, how, where = said.split()
            if how == "to":
                return MoveToSpace(item_id=ids[moved], space_id=home)
            return ChangeParent(item_id=ids[moved], parent_id=ids.get(where))

        for each in there:
            await run(session, change(each))
        if chain is None:
            await run(session, change(last))
            return
        with pytest.raises(BlocksWhatIsInItError if chain == "in it" else BlocksLoopError) as refused:
            await run(session, change(last))
        if isinstance(refused.value, BlocksLoopError):
            assert [each.title + " in" * each.is_in_next for each in refused.value.chain] == chain
