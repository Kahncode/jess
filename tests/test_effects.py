"""Effects (tech §1.5): done once, for exactly what was approved, and never after your no."""

import asyncio
from collections.abc import Callable
from functools import partial
from pathlib import Path
from uuid import UUID

import httpx2
import pytest
from sqlalchemy import select, text

from jess.chat.changed import read_approvals
from jess.commands import Actor, execute, undo
from jess.commands.decisions.answering import AnswerDecision, DismissDecision
from jess.commands.decisions.beside import EffectBeside
from jess.commands.decisions.inbox import read_inbox_beside
from jess.commands.decisions.templates import ApproveAnswer, ConfirmAnswer
from jess.commands.decisions.views import InvalidAnswerError, database_now
from jess.commands.effects import deciding
from jess.commands.effects.doing import make_approved
from jess.commands.effects.journal import StartEffect
from jess.commands.effects.requesting import DeclinedError
from jess.commands.effects.trust import SetTrustRule
from jess.commands.effects.uncertain import settle
from jess.commands.undo import ChangedSinceError
from jess.db.chat_models import Chat
from jess.db.database import Database
from jess.jobs import Work
from shared.effect_contract import Level
from tests.effect_desk import EffectDesk, PayThing, RenameThing, Things, effect_desk

MARTA, ANNA = "marta@example.com", "anna@example.com"
WORDS = "no answer"


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> EffectDesk:
    return await effect_desk(Work(database, user_id), tmp_path)


async def allow(desk: EffectDesk, recipient: str | None = None, level: Level = Level.TELL) -> None:
    rule = SetTrustRule(
        connection="jess", action="tests.move", space_id=desk.space_id, recipient=recipient, level=level
    )
    async with desk.work.transaction() as session:
        await execute(session, rule, actor=Actor.YOU)


async def test_what_you_ask_for_in_a_chat_and_can_undo_is_done_at_once_and_only_once(desk: EffectDesk) -> None:
    async with desk.run("chat") as held:
        first = await desk.want(held, desk.move())
        again = await desk.want(held, desk.move())  # though the first changed the thing's version

        assert (first.state, again.state, desk.things.moves) == ("done", "done", ["Thursday"])
        (row,) = await desk.effects()
        assert (row.state, row.allowed_by) == ("done", "message")
        assert (row.run_id, row.fence_token) == (held.id, held.fence.token)
        assert row.message_id is not None


async def test_one_run_may_move_a_thing_there_and_back(desk: EffectDesk) -> None:
    async with desk.run("chat") as held:
        for to in ("Thursday", "Friday", "Thursday"):
            assert (await desk.want(held, desk.move(to=to))).state == "done"

    assert desk.things.moves == ["Thursday", "Friday", "Thursday"]


async def test_a_yes_waits_ten_seconds_then_is_carried_out_once(desk: EffectDesk) -> None:
    card = await desk.asked(desk.move(guests=(MARTA,)))
    assert (await desk.effects(), desk.things.moves) == ([], [])

    done = await desk.answer(card)

    assert done.value.held_s == 10
    (row,) = await desk.effects()
    assert (row.state, (row.not_before - row.created_at).total_seconds()) == ("waiting", 10)
    async with desk.work.transaction() as session:
        jobs = "SELECT scheduled_at FROM procrastinate_jobs WHERE task_name = 'effects.carry_out'"
        assert (await session.execute(text(jobs))).scalars().all() == [row.not_before]

    row = await desk.carry_out()
    await desk.carry_out()

    assert (row.state, row.allowed_by, row.decision_id, desk.things.moves) == (
        "done",
        "approval",
        card.id,
        ["Thursday"],
    )
    async with desk.work.transaction() as session:
        assert done.change_set_id is not None
        with pytest.raises(ChangedSinceError):
            await undo(session, done.change_set_id, actor=Actor.YOU)


async def test_undo_within_ten_seconds_stops_it_and_asks_again(desk: EffectDesk) -> None:
    done = await desk.answer(await desk.asked(desk.move(guests=(MARTA,))), dont_ask_again=True)
    (row,) = await desk.effects()

    async with desk.work.transaction() as session:
        assert done.change_set_id is not None
        await undo(session, done.change_set_id, actor=Actor.YOU)
    await make_approved(desk.work, desk.client, row.id)

    assert (await desk.effects(), desk.things.moves, len(await desk.open_cards())) == ([], [], 1)
    # Its rule went with it
    assert (await desk.asked(desk.move(guests=(MARTA,)))).payload.title == "Move dentist to Thursday"


async def test_a_target_changed_since_the_yes_is_left_alone_and_a_new_card_says_what_changed(desk: EffectDesk) -> None:
    card = await desk.asked(desk.move())
    await desk.answer(card)
    desk.things.edit("Friday")

    row = await desk.carry_out()

    assert (row.state, desk.things.moves) == ("asked_again", [])
    (new,) = await desk.open_cards()
    assert new["id"] != card.id
    assert new["payload"]["facts"][0] == {"label": "Changed: When", "value": "Monday → Friday"}
    # The new yes is for it as it is now
    async with desk.work.transaction() as session:
        yes = AnswerDecision(decision_id=new["id"], version=new["version"], answer=ApproveAnswer(approved=True))
        await execute(session, yes, actor=Actor.YOU)
    assert ((await desk.carry_out()).state, desk.things.moves) == ("done", ["Thursday"])


async def test_the_chat_that_asked_shows_the_new_card_and_the_message_it_comes_from(desk: EffectDesk) -> None:
    async with desk.run("chat") as held:
        card = (await desk.want(held, desk.move(guests=(MARTA,)))).card
    assert card is not None
    await desk.answer(card)
    desk.things.edit("Friday")
    await desk.carry_out()

    async with desk.work.transaction() as session:
        chat_id = (await session.execute(select(Chat.id))).scalar_one()
        (again,) = [each for each in await read_approvals(session, chat_id) if each.state == "open"]
        inbox = await read_inbox_beside(session)
        (shown,) = [*inbox.today, *inbox.this_week, *inbox.no_rush]

    assert again.id == shown.id != card.id
    assert isinstance(shown.beside, EffectBeside)
    assert shown.beside.asked is not None
    assert (shown.beside.asked.chat_id, shown.beside.asked.text) == (chat_id, "Move it")


async def test_a_yes_too_old_is_asked_again(desk: EffectDesk) -> None:
    await desk.answer(await desk.asked(desk.move()))
    await desk.write("UPDATE approval_grants SET expires_at = now()")

    assert ((await desk.carry_out()).state, desk.things.moves, len(await desk.open_cards())) == ("asked_again", [], 1)


@pytest.mark.parametrize(("happened", "state"), [(True, "done"), (False, "failed")])
async def test_one_cut_by_a_restart_is_uncertain_and_only_you_settle_it(
    desk: EffectDesk,
    happened: bool,  # noqa: FBT001
    state: str,
) -> None:
    await desk.answer(await desk.asked(desk.move()))
    (row,) = await desk.effects()
    async with desk.work.transaction() as session:
        await execute(session, StartEffect(effect_id=row.id), actor=Actor.JESS)

    async with desk.work.transaction() as session:
        await settle(session, "api", await database_now(session))
    assert (await desk.effects())[0].state == "running"  # another process's
    async with desk.work.transaction() as session:
        await settle(session, "worker", await database_now(session))
    row = await desk.carry_out()

    assert (row.state, desk.things.moves) == ("uncertain", [])
    (card,) = await desk.open_cards()
    assert (card["payload"]["yes_label"], card["payload"]["no_label"]) == ("It moved", "It didn't")
    async with desk.work.transaction() as session:
        answer = ConfirmAnswer(confirmed=happened)
        said = AnswerDecision(decision_id=card["id"], version=card["version"], answer=answer)
        await execute(session, said, actor=Actor.YOU)
    assert ((await desk.effects())[0].state, desk.things.moves) == (state, [])


async def test_a_yes_that_waited_while_jess_was_down_is_queued_again(desk: EffectDesk) -> None:
    await desk.answer(await desk.asked(desk.move()))
    async with desk.work.transaction() as session:
        await session.execute(text("DELETE FROM procrastinate_events"))
        await session.execute(text("DELETE FROM procrastinate_jobs"))
    async with desk.work.transaction() as session:
        await settle(session, "worker", await database_now(session))
        assert (await session.execute(text("SELECT count(*) FROM procrastinate_jobs"))).scalar_one() == 1


def refused(_: Things) -> httpx2.Response:
    return httpx2.Response(500)


def lost(_: Things) -> httpx2.Response:
    raise httpx2.ReadTimeout(WORDS)


def landed_then_lost(things: Things) -> httpx2.Response:
    things.edit(things.moves[-1])
    raise httpx2.ReadTimeout(WORDS)


@pytest.mark.parametrize(
    ("instead", "state", "tries_again"),
    [(refused, "failed", True), (lost, "uncertain", False), (landed_then_lost, "uncertain", False)],
)
async def test_only_one_known_not_to_be_made_may_be_tried_again(
    desk: EffectDesk,
    instead: Callable[[Things], httpx2.Response],
    state: str,
    tries_again: bool,  # noqa: FBT001
) -> None:
    desk.things.instead = partial(instead, desk.things)
    async with desk.run("chat") as held:
        assert (await desk.want(held, desk.move())).state == state
    async with desk.run("chat") as held:
        await desk.want(held, desk.move())

    assert len(desk.things.moves) == (2 if tries_again else 1)


async def test_a_stop_while_it_is_made_leaves_it_uncertain(desk: EffectDesk) -> None:
    def stopped() -> httpx2.Response:
        raise asyncio.CancelledError

    desk.things.instead = stopped
    async with desk.run("chat") as held:
        with pytest.raises(asyncio.CancelledError):
            await desk.want(held, desk.move())

    assert (await desk.effects())[0].state == "uncertain"


@pytest.mark.parametrize("how", ["no", "dismissed"])
async def test_after_a_no_only_a_later_message_of_yours_brings_it_back(desk: EffectDesk, how: str) -> None:
    async with desk.run("chat") as before:
        card = await desk.asked(desk.move(guests=(MARTA,)))
        if how == "no":
            await desk.answer(card, approved=False)
        else:
            async with desk.work.transaction() as session:
                await execute(session, DismissDecision(decision_id=card.id, version=card.version), actor=Actor.YOU)
        with pytest.raises(DeclinedError):
            await desk.want(before, desk.move(guests=(MARTA,)))
    async with desk.run() as routine:
        for reworded in ("Thursday", "Friday"):
            with pytest.raises(DeclinedError):
                await desk.want(routine, desk.move(guests=(MARTA,), to=reworded))
        # Another action on it, and the same on another thing
        assert (await desk.want(routine, desk.move(RenameThing))).state == "asked"
        assert (await desk.want(routine, desk.move(thing="lunch"))).state == "asked"
    async with desk.run("chat") as later:
        assert (await desk.want(later, desk.move(guests=(MARTA,)))).state == "asked"


async def test_a_card_left_to_expire_is_a_no_from_its_expiry_though_no_job_marked_it(desk: EffectDesk) -> None:
    card = await desk.asked(desk.move(guests=(MARTA,)))
    await desk.write(f"UPDATE decisions SET expires_at = now() WHERE id = '{card.id}'")  # noqa: S608 - the test's own

    async with desk.run() as routine:
        with pytest.raises(DeclinedError):
            await desk.want(routine, desk.move(guests=(MARTA,)))
    async with desk.run("chat") as later:
        assert (await desk.want(later, desk.move(guests=(MARTA,)))).state == "asked"


async def test_a_yes_whose_target_cannot_be_read_ends_failed(desk: EffectDesk) -> None:
    await desk.answer(await desk.asked(desk.move()))
    desk.things.unreadable = True

    assert ((await desk.carry_out()).state, desk.things.moves) == ("failed", [])


async def test_a_no_with_a_reason_is_no_final_no(desk: EffectDesk) -> None:
    await desk.answer(await desk.asked(desk.move()), approved=False, reason="Friday suits me better")

    assert (await desk.asked(desk.move(to="Friday"))).payload.title == "Move dentist to Friday"


async def test_the_tick_allows_the_same_from_now_on_and_no_more(desk: EffectDesk) -> None:
    card = await desk.asked(desk.move(guests=(MARTA,)))
    assert card.payload.template == "approve"
    assert card.payload.tick == f"Don't ask again to move things with {MARTA}"
    await desk.answer(card, dont_ask_again=True)

    async with desk.run() as held:
        next_one = await desk.want(held, desk.move(guests=(MARTA,), thing="lunch"))
        beyond = await desk.want(held, desk.move(guests=(MARTA, ANNA), thing="dinner"))

    assert (next_one.state, beyond.state, desk.things.moves) == ("done", "asked", ["Thursday"])
    row = (await desk.effects())[-1]
    assert (row.allowed_by, row.level) == ("rule", "tell")


async def test_no_tick_for_money_nor_beside_a_warning(desk: EffectDesk, monkeypatch: pytest.MonkeyPatch) -> None:
    async def wary(*_: object) -> str:
        return "Looks odd"

    money = await desk.asked(desk.move(PayThing))
    monkeypatch.setattr(deciding, "CHECKS", [wary])
    await allow(desk)
    warned = await desk.asked(desk.move())  # asked though a rule allows it

    for card in (money, warned):
        assert card.payload.template == "approve"
        assert card.payload.tick is None
        with pytest.raises(InvalidAnswerError):
            await desk.answer(card, dont_ask_again=True)


async def test_a_tainted_run_reaches_only_those_a_rule_names_without_a_card(desk: EffectDesk) -> None:
    await allow(desk)
    async with desk.run("chat", tainted=True) as held:
        assert (await desk.want(held, desk.move(guests=(MARTA,)))).state == "asked"
        assert (await desk.want(held, desk.move(thing="lunch"))).state == "done"
        await allow(desk, MARTA)
        assert (await desk.want(held, desk.move(guests=(MARTA,)))).state == "done"
