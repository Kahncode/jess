"""Archiving and labelling (features §14, D141): on one card for them all, only where you allowed it, and undone in Gmail."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid7

import httpx2
import pytest
from sqlalchemy import select

from jess.commands import Actor, execute
from jess.commands.decisions.answering import AnswerDecision
from jess.commands.decisions.templates import ApproveAnswer
from jess.commands.decisions.views import database_now
from jess.commands.mail.organizing import acts_alone, organize, own_labels
from jess.commands.mail_sorting.learning import CorrectSorting
from jess.commands.mail_sorting.reading import EmailRead
from jess.commands.mail_sorting.waiting import note_sorted
from jess.db.database import Database
from jess.db.mail_models import EmailRow
from jess.db.models import ChangeSet
from jess.jobs import Work
from jess.settings import JessSettings
from shared.sign_in_contract import Provider, connection_name
from tests.conftest import write_headers
from tests.effect_desk import EffectDesk, Things
from tests.fake_openrouter import FakeOpenRouter
from tests.mail_desk import NOW, MailDesk, mail_desk


@dataclass
class Organizing:
    mail: MailDesk
    effects: EffectDesk

    async def receive(self, *subjects: str) -> tuple[list[str], list[UUID]]:
        """At Gmail, then in Jess."""
        ids = [self.mail.box.receive(each, at=NOW) for each in subjects]
        await self.mail.read()
        async with self.mail.session() as session:
            rows = await session.execute(select(EmailRow.external_id, EmailRow.id))
            found = {row.external_id: row.id for row in rows}
        return ids, [found[each] for each in ids]

    async def ask(self, archive: tuple[UUID, ...] = (), label: dict[str, tuple[UUID, ...]] | None = None) -> None:
        async with self.effects.run(tainted=True) as held:
            await organize(held, self.mail.account, archive=archive, label=label or {})

    async def yes(self) -> str:
        """To the only open card, then ten seconds later: how it ended."""
        (card,) = await self.effects.open_cards()
        said = AnswerDecision(decision_id=card["id"], version=card["version"], answer=ApproveAnswer(approved=True))
        async with self.mail.session() as session:
            await execute(session, said, actor=Actor.YOU)
        return (await self.effects.carry_out()).state

    async def undo_move(self) -> httpx2.Response:
        async with self.mail.session() as session:
            query = select(ChangeSet.id).where(ChangeSet.command == "mail.record_move", ChangeSet.undoes.is_(None))
            (change_set_id,) = (await session.execute(query)).scalars()
        return await self.mail.jess.api.post(f"/api/activity/{change_set_id}/undo", headers=write_headers())

    def places(self, email_id: str) -> set[str]:
        return set(self.mail.box.messages[email_id]["labelIds"]) - {"UNREAD"}

    @property
    def writes(self) -> list[httpx2.Request]:
        return [each for each in self.mail.jess.google.requests if each.url.path.endswith("/batchModify")]


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Organizing]:
    async with mail_desk(settings, database, user_id, tmp_path, organize=True) as mail:
        jess = mail.jess
        effects = EffectDesk(Work(database, user_id), jess.secrets, Things(), FakeOpenRouter(), jess.space, uuid7())
        yield Organizing(mail, effects)


async def test_one_card_archives_several_emails_and_undo_puts_back_those_it_moved(desk: Organizing) -> None:
    (sale, news, mine), rows = await desk.receive("Sale", "News", "Mine")

    await desk.ask(archive=tuple(rows))
    (card,) = await desk.effects.open_cards()
    assert (card["payload"]["title"], desk.writes) == ("Archive 3 emails", [])
    assert "Marta Example: Sale" in [each["value"] for each in card["payload"]["facts"]]
    # You archive one yourself before you answer
    desk.mail.box.move(mine, take="INBOX")

    assert await desk.yes() == "done"

    assert [desk.places(each) for each in (sale, news, mine)] == [set(), set(), set()]
    # You throw one away since
    desk.mail.box.move(news, add="TRASH")
    undone = await desk.undo_move()
    assert undone.status_code == 200, undone.text
    assert [desk.places(each) for each in (sale, news, mine)] == [{"INBOX"}, {"TRASH"}, set()]


async def test_an_email_you_say_matters_after_the_card_came_stays_in_the_inbox(desk: Organizing) -> None:
    (sale, news), rows = await desk.receive("Sale", "News")
    await desk.ask(archive=tuple(rows))
    async with desk.mail.session() as session:
        read = EmailRead(number=0, needs_user=False, archive=True)
        await note_sorted(session, rows[0], await database_now(session), "sorted", read=read)
        await execute(session, CorrectSorting(email_id=rows[0], matters=True), actor=Actor.YOU)

    assert await desk.yes() == "done"

    assert (desk.places(sale), desk.places(news)) == ({"INBOX"}, set())


async def test_a_label_of_yours_goes_on_by_your_rule_without_a_card_and_comes_off_again(desk: Organizing) -> None:
    label = desk.mail.box.add_label("Invoices")
    (invoice, labelled), rows = await desk.receive("Invoice", "Older one")
    desk.mail.box.move(labelled, add=label)
    async with desk.mail.session() as session:
        # Neither Gmail's own nor Jess's
        offered = await own_labels(session, desk.mail.jess.secrets, desk.mail.account)
        assert [(each.external_id, each.name) for each in offered] == [(label, "Invoices")]
        assert not await acts_alone(session, desk.mail.account, "mail.label")
    await desk.effects.allow(action="mail.label", connection=connection_name(Provider.GOOGLE, desk.mail.account))
    jesss = next(key for key, name in desk.mail.box.labels.items() if name == "Jess: manage")

    await desk.ask(label={label: tuple(rows), jesss: tuple(rows)})

    async with desk.mail.session() as session:
        assert await acts_alone(session, desk.mail.account, "mail.label")
        assert not await acts_alone(session, desk.mail.account, "mail.archive")
    assert (await desk.effects.open_cards(), len(desk.writes)) == ([], 1)
    assert (desk.places(invoice), desk.places(labelled)) == ({"INBOX", label}, {"INBOX", label})
    assert (await desk.undo_move()).status_code == 200
    assert (desk.places(invoice), desk.places(labelled)) == ({"INBOX"}, {"INBOX", label})


async def test_with_it_off_nothing_is_offered_and_a_yes_given_before_does_nothing(desk: Organizing) -> None:
    label = desk.mail.box.add_label("Invoices")
    (sale, _), (first, second) = await desk.receive("Sale", "News")
    await desk.ask(archive=(first,))

    await desk.mail.choose(on=True, organize=False)

    assert await desk.yes() == "failed"
    await desk.ask(archive=(second,), label={label: (second,)})
    async with desk.mail.session() as session:
        assert await own_labels(session, desk.mail.jess.secrets, desk.mail.account) == []
    assert (await desk.effects.open_cards(), desk.writes, desk.places(sale)) == ([], [], {"INBOX"})


async def test_what_is_archived_or_gone_already_is_not_asked_about(desk: Organizing) -> None:
    (archived, thrown), rows = await desk.receive("Sale", "News")
    desk.mail.box.move(archived, take="INBOX")
    desk.mail.box.move(thrown, add="TRASH")

    await desk.ask(archive=tuple(rows))

    assert await desk.effects.open_cards() == []
