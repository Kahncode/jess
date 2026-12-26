"""
Archiving emails and labelling them (features §14, D141), as effects: several of one account at once, on one card.

They touch only you and can be undone, so a rule may let them go alone; without one, each asks. The account must allow
them when they are asked for, and again when they are made.
"""

from abc import abstractmethod
from typing import Annotated, ClassVar
from uuid import UUID

from pydantic import Field
from sqlalchemy import select

from jess.commands.decisions.templates import Fact, PlainText
from jess.commands.effects.actions import (
    Declared,
    Doing,
    Effect,
    EffectFailedError,
    TargetState,
    register_effect,
)
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.mail.moves import RecordMove, is_so
from jess.commands.mail.opening import open_mail
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import MailCorrection
from jess.providers.mail import MailProvider
from jess.providers.problems import PermissionMissingError, ProviderError, UnreachableError
from jess.providers.writing import WriteError
from shared.mail_contract import INBOX, MOST_ORGANIZED, MailAction, MailChange
from shared.secrets_contract import Connection
from shared.sign_in_contract import Permission, Provider

# Emails shown on the card
MOST_SHOWN = 8
_LABEL_SHOWN = 60


class NoAnswerFromMailError(CommandError):
    """The emails may have been moved: only the mailbox tells, so the effect is `uncertain`."""

    code = "mail_no_answer"

    def __init__(self) -> None:
        super().__init__("The mailbox didn't answer")


class _Organizing(Effect):
    provider: ClassVar[Provider | None] = Provider.GOOGLE
    connection: Connection
    connection_id: UUID
    space_id: UUID
    # The account's name, for the card
    account: PlainText
    # The provider's
    email_ids: Annotated[tuple[str, ...], Field(min_length=1, max_length=MOST_ORGANIZED)]
    # Who sent each of the first ones and its subject: someone else's words, shown on the card alone
    shown: Annotated[tuple[PlainText, ...], Field(max_length=MOST_SHOWN)]

    @abstractmethod
    def change(self) -> MailChange:
        """The most that is written: `secrets` lets the request name no other email, and no other place."""

    @abstractmethod
    def done(self, count: int) -> str:
        """For Activity: "Archived 3 emails"."""

    async def read_target(self, doing: Doing) -> TargetState | None:
        """No version: an email you moved meanwhile is passed over, and is no reason to ask again."""
        await self._open(doing)
        return None

    def declare(self, target: TargetState | None) -> Declared:  # noqa: ARG002
        change = self.change()
        return Declared(
            connection=self.connection,
            space_id=self.space_id,
            target=change.target,
            reaches_others=False,
            undoable=True,
            mail=change,
        )

    def facts(self, target: TargetState | None) -> list[Fact]:  # noqa: ARG002
        count = len(self.email_ids)
        more = count - len(self.shown)
        found = [Fact(label="Emails" if count > 1 else "Email", value=each) for each in self.shown]
        if more:
            found.append(Fact(label="And", value=f"{more} more"))
        return [Fact(label="Account", value=self.account), *found]

    def for_checker(self, target: TargetState | None) -> list[Fact]:  # noqa: ARG002 - it reaches nobody
        return [Fact(label="Emails", value=str(len(self.email_ids)))]

    async def _open(self, doing: Doing) -> MailProvider:
        """Raises `EffectFailedError` when the account doesn't allow it, or can't be used."""
        try:
            async with doing.work.outside_run().transaction() as session:
                return await open_mail(session, doing.client, self.connection_id, Permission.MAIL_ORGANIZE)
        except PermissionMissingError:
            words = "Labelling and archiving are off for this account"
        except ProviderError:
            words = "I can't use this mailbox now: look at the account in Connections"
        raise EffectFailedError(words)

    async def _kept(self, doing: Doing) -> set[str]:  # noqa: ARG002
        """Those you since said to leave where they are."""
        return set()

    async def perform(self, doing: Doing) -> None:
        mail, change = await self._open(doing), self.change()
        try:
            there = await mail.places(self.email_ids)
        except ProviderError:
            words = "The mailbox isn't answering now"
            raise EffectFailedError(words) from None
        kept = await self._kept(doing)
        left = [each for each in self.email_ids if each in there and each not in kept]
        moved = tuple(each for each in left if not is_so(change, there[each]))
        if not moved:
            words = "There is nothing left to do for these emails"
            raise EffectFailedError(words)
        change = change.model_copy(update={"ids": moved})
        await self._write(mail, change)
        said = RecordMove(
            effect_id=UUID(doing.key),
            connection_id=self.connection_id,
            space_id=self.space_id,
            change=change,
            summary=self.done(len(moved)),
        )
        # Whatever became of the run: they moved, so there is something to undo
        async with doing.work.outside_run().transaction() as session:
            await execute(session, said, actor=Actor.JESS)

    async def _write(self, mail: MailProvider, change: MailChange) -> None:
        try:
            await mail.organize(change)
        except UnreachableError:
            pass  # read below: it may have been made
        except WriteError, ProviderError:
            words = "Gmail or my own rules don't let me move these emails"
            raise EffectFailedError(words) from None
        else:
            return
        try:
            now = await mail.places(change.ids)
        except ProviderError:
            raise NoAnswerFromMailError from None
        if not all(is_so(change, places) for places in now.values()):
            raise NoAnswerFromMailError


def emails(count: int) -> str:
    return "one email" if count == 1 else f"{count} emails"


@register_effect
class ArchiveEmails(_Organizing):
    action = MailAction.ARCHIVE.value
    does = "archive emails"
    happened, did_not = "They are archived", "They aren't"
    yes_label, no_label = "Archive", "Leave"

    def change(self) -> MailChange:
        return MailChange(ids=self.email_ids, remove=(INBOX,))

    def title(self) -> str:
        return f"Archive {emails(len(self.email_ids))}"

    def done(self, count: int) -> str:
        return f"Archived {emails(count)}"

    async def _kept(self, doing: Doing) -> set[str]:
        """One that matters stays in the inbox, also when you say so after its card came."""
        query = select(EmailRow.external_id).join(MailCorrection, MailCorrection.email_id == EmailRow.id)
        query = query.where(
            EmailRow.connection_id == self.connection_id,
            EmailRow.external_id.in_(self.email_ids),
            MailCorrection.matters,
        )
        async with doing.work.outside_run().transaction() as session:
            return set((await session.execute(query)).scalars())


@register_effect
class LabelEmails(_Organizing):
    action = MailAction.LABEL.value
    does = "label emails"
    happened, did_not = "They have the label", "They don't"
    yes_label, no_label = "Label", "Don't"
    label_id: str
    label_name: str

    @property
    def _named(self) -> str:
        name = " ".join(self.label_name.split())
        return f'"{name if len(name) <= _LABEL_SHOWN else name[: _LABEL_SHOWN - 1] + "…"}"'

    def change(self) -> MailChange:
        return MailChange(ids=self.email_ids, add=(self.label_id,))

    def title(self) -> str:
        return f"Put the label {self._named} on {emails(len(self.email_ids))}"

    def done(self, count: int) -> str:
        return f"Put the label {self._named} on {emails(count)}"
