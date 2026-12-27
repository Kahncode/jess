"""
What every adapter of `MailProvider` must do (tech §5.1): the same tests run against each.

An adapter's tests subclass `MailContract` and give it, for each situation, a provider in it.
"""

from abc import ABC, abstractmethod
from datetime import UTC, datetime
from enum import StrEnum

import pytest

from jess.providers.mail import (
    Attachment,
    AttachmentTooLargeError,
    DraftChangedError,
    DraftContent,
    DraftRef,
    EmailRef,
    MailProvider,
    Passage,
    Person,
    PositionForgottenError,
)
from jess.providers.problems import Api, ApiSwitchedOffError, PermissionMissingError, Problem, ProviderError
from shared.mail_contract import MailChange, MailLabel
from shared.sign_in_contract import Permission

BUDGET, ANSWER, IN_SPAM, RESTORED = "18f1", "18f3", "18f2", "18f5"
SINCE = datetime(2026, 12, 24, 10, tzinfo=UTC)
# The label "Jess" by its id, though you renamed it
KNOWN = {MailLabel.TASK: "Label_7"}
MARTA = Person("marta@example.com", "Marta Éxample")
BUDGET_TEXT = "The draft is attached.\nCan you answer by Monday?"
REPLY = DraftContent(
    to=("marta@example.com",),
    subject="Re: Budget 2027",
    text="Monday works.\n",
    thread_id=BUDGET,
    in_reply_to="<budget-1@example.com>",
    references="<budget-1@example.com>",
)


class MailSituation(StrEnum):
    # An email about a budget with two attachments and your answer, in one thread with a draft and one in the trash;
    # another in Spam, and one you took out of the trash. The draft `r-501` answers the first one
    MAILBOX = "mailbox"
    # You changed the draft since
    DRAFT_CHANGED = "draft_changed"
    UNREADABLE = "unreadable"
    PERMISSION_MISSING = "permission_missing"
    API_SWITCHED_OFF = "api_switched_off"
    SIGN_IN_ENDED = "sign_in_ended"
    RATE_LIMITED = "rate_limited"
    UNREACHABLE = "unreachable"


class MailContract(ABC):
    @abstractmethod
    def provider(self, situation: MailSituation) -> MailProvider: ...

    async def test_what_is_new_is_found_once_and_never_spam_or_a_draft(self) -> None:
        mail = self.provider(MailSituation.MAILBOX)

        new = await mail.read_new("1000")

        ids = [EmailRef(BUDGET, BUDGET), EmailRef(ANSWER, BUDGET), EmailRef(RESTORED, RESTORED)]
        assert (list(new.found), new.position) == (ids, "1200")
        assert await mail.position() == "1200"
        with pytest.raises(PositionForgottenError):
            await mail.read_new("7")
        assert await mail.list_since(SINCE) == (EmailRef(BUDGET, BUDGET), EmailRef(ANSWER, BUDGET))

    async def test_where_emails_are_and_which_labels_are_yours(self) -> None:
        mail = self.provider(MailSituation.MAILBOX)

        # One Jess's by its id, one by its name; and nothing of an email in Spam
        assert await mail.own_labels() == {"Label_11": "Invoices"}
        there = await mail.places([BUDGET, IN_SPAM])
        assert there.keys() == {BUDGET}
        assert "INBOX" in there[BUDGET]
        await mail.organize(MailChange(ids=(BUDGET,), remove=("INBOX",)))

    async def test_an_email_says_who_wrote_it_and_whose_words_it_holds(self) -> None:
        mail = self.provider(MailSituation.MAILBOX)

        budget = await mail.read_email(BUDGET)
        answer = await mail.read_email(ANSWER)

        assert budget is not None
        assert answer is not None
        headers = budget.headers
        assert (headers.sender, headers.subject) == (MARTA, "Budget 2027 \u2013 draft")
        assert headers.at == datetime(2026, 12, 24, 9, tzinfo=UTC)
        assert headers.to == (
            Person("alex.example@gmail.com", "Alex Example"),
            Person("marc@example.org", "Sample, Marc"),
        )
        assert (headers.cc, headers.message_id) == ((Person("team@example.com"),), "<budget-1@example.com>")
        assert (headers.sent, headers.follows, headers.automatic) == (False, False, False)
        assert budget.text == (Passage(BUDGET_TEXT, yours=False),)
        assert [(each.name, each.size) for each in budget.attachments] == [
            ("budget 2027.pdf", 14),
            ("everything.zip", 20_000_000),
        ]
        # Yours, but for what it quotes, its subject included
        assert (answer.headers.sent, answer.headers.your_subject) == (True, False)
        own, quoted = answer.text
        assert own == Passage("Monday works.", yours=True)
        assert (quoted.yours, "Can you answer" in quoted.text, "Marta" in quoted.text) == (False, True, True)
        assert await mail.read_headers(BUDGET) == headers

    async def test_a_thread_has_its_emails_and_the_labels_you_gave_it(self) -> None:
        thread = await self.provider(MailSituation.MAILBOX).read_thread(BUDGET)

        assert thread is not None
        assert [each.headers.ref.external_id for each in thread.emails] == [BUDGET, ANSWER]
        assert thread.labels == {MailLabel.TASK}

    async def test_the_emails_with_a_label_of_jess_are_listed(self) -> None:
        mail = self.provider(MailSituation.MAILBOX)
        (first, *_) = await mail.labelled(MailLabel.TASK)
        thread = await mail.read_thread(first.thread_id)
        assert thread is not None
        assert MailLabel.TASK in thread.labels
        assert await mail.labelled(MailLabel.FOLLOW) == ()

    async def test_a_search_gives_headers_and_leaves_spam_out(self) -> None:
        found = await self.provider(MailSituation.MAILBOX).search("budget", 5)

        assert [each.ref.external_id for each in found] == [ANSWER, BUDGET]

    async def test_what_is_in_spam_or_gone_is_not_there(self) -> None:
        mail = self.provider(MailSituation.MAILBOX)

        for email_id in (IN_SPAM, "18f9"):
            assert await mail.read_headers(email_id) is None
            assert await mail.read_email(email_id) is None
            assert await mail.read_attachment(email_id, Attachment("a", "a.pdf", "application/pdf", 1)) is None

    async def test_an_attachment_is_read_alone_and_a_large_one_never(self) -> None:
        mail = self.provider(MailSituation.MAILBOX)
        email = await mail.read_email(BUDGET)
        assert email is not None
        budget, everything = email.attachments

        assert await mail.read_attachment(BUDGET, budget) == b"%PDF-1.7 \xff\xfe\xfb\n "
        with pytest.raises(AttachmentTooLargeError):
            await mail.read_attachment(BUDGET, everything)

    async def test_each_label_is_found_by_its_id_then_by_its_name_or_made(self) -> None:
        ready = await self.provider(MailSituation.MAILBOX).ready_labels(KNOWN)

        assert ready == {MailLabel.TASK: "Label_7", MailLabel.MANAGE: "Label_9", MailLabel.FOLLOW: "Label_12"}

    async def test_a_draft_is_written_read_and_changed_with_its_version(self) -> None:
        mail = self.provider(MailSituation.MAILBOX)

        made = await mail.create_draft(REPLY)
        read = await mail.read_draft("r-501")
        changed = await mail.change_draft("r-501", made.version, REPLY)
        await mail.delete_draft("r-501", changed.version)

        assert made == DraftRef("r-501", BUDGET, "18fa")
        assert read is not None
        assert (read.ref, read.content) == (made, REPLY.model_copy(update={"text": "Monday works."}))
        assert changed == DraftRef("r-501", BUDGET, "18fb")
        assert await mail.read_draft("r-502") is None

    async def test_a_draft_you_changed_is_left_as_it_is(self) -> None:
        mail = self.provider(MailSituation.DRAFT_CHANGED)

        with pytest.raises(DraftChangedError):
            await mail.change_draft("r-501", "18fa", REPLY)
        with pytest.raises(DraftChangedError):
            await mail.delete_draft("r-501", "18fa")

    @pytest.mark.parametrize(
        ("situation", "problem"),
        [
            (MailSituation.UNREADABLE, Problem.UNREACHABLE),
            (MailSituation.PERMISSION_MISSING, Problem.PERMISSION_MISSING),
            (MailSituation.API_SWITCHED_OFF, Problem.API_SWITCHED_OFF),
            (MailSituation.SIGN_IN_ENDED, Problem.SIGN_IN_ENDED),
            (MailSituation.RATE_LIMITED, Problem.RATE_LIMITED),
            (MailSituation.UNREACHABLE, Problem.UNREACHABLE),
        ],
    )
    async def test_each_failure_is_its_own_typed_problem(self, situation: MailSituation, problem: Problem) -> None:
        mail = self.provider(situation)

        for ask in (mail.position(), mail.read_new("1000"), mail.search("budget", 5), mail.read_email(BUDGET)):
            with pytest.raises(ProviderError) as failed:
                await ask
            assert failed.value.problem == problem
            if isinstance(failed.value, PermissionMissingError):
                assert failed.value.permission is Permission.MAIL_READ
            if isinstance(failed.value, ApiSwitchedOffError):
                assert failed.value.api is Api.MAIL
