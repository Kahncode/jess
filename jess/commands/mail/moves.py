"""
What Jess did to where your emails are, and your undo of it (tech §2.7, §5.1).

Each move is a row in a change set of its own. Undoing that puts the emails back in the mailbox first, then takes the
row away: your undo is its own yes, for that one change, so it makes a grant, used at once. Never in a run.
"""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Self
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.views import read_row
from jess.commands.layer import Command, CommandError, Done
from jess.commands.mail.opening import open_mail
from jess.commands.secrets.calling import Sent
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import EffectNotAllowedError, SecretsUnavailableError, VaultCannotOpenError
from jess.db.change_models import Change
from jess.db.mail_move_models import MailMove
from jess.db.user import require_user
from jess.providers.problems import ProviderError
from jess.providers.writing import WriteError
from shared.effect_contract import Claim, Grant
from shared.mail_contract import INBOX, MailAction, MailChange
from shared.sign_in_contract import Permission, Provider, connection_name

_GOOD_FOR = timedelta(minutes=5)


class NotPutBackError(CommandError):
    """Nothing was undone: the emails are as Jess left them."""

    code = "mail_not_put_back"

    def __init__(self) -> None:
        super().__init__("I couldn't change this mailbox: look at the account in Connections, then try again")


class RecordMove(Command[None]):
    """Archived, or labelled. Apart from its run's other changes: undone, only the emails go back."""

    command = "mail.record_move"
    apart = True
    effect_id: UUID
    connection_id: UUID
    space_id: UUID
    # Only those it moved
    change: MailChange
    # What was done, in plain words
    summary: str

    async def apply(self, session: AsyncSession) -> Done[None]:
        ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "effect_id": self.effect_id}
        added, removed = next(iter(self.change.add), None), next(iter(self.change.remove), None)
        values = {"connection_id": self.connection_id, "added": added, "removed": removed}
        await session.execute(insert(MailMove).values(**ids, **values, email_ids=list(self.change.ids)))
        return Done(self.summary, None, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.mail.choosing import ChooseMail  # noqa: PLC0415 - only its example

        connection = await read_row(session, (await ChooseMail.example(session)).connection_id)
        return cls(
            effect_id=uuid.uuid7(),
            connection_id=connection.id,
            space_id=connection.space_id,
            change=MailChange(ids=("18f1",), remove=(INBOX,)),
            summary="Archived one email",
        )


async def moved_by(session: AsyncSession, change_set_id: UUID) -> list[MailMove]:
    added = select(Change.row_id).where(
        Change.change_set_id == change_set_id, Change.table_name == MailMove.__tablename__, Change.before.is_(None)
    )
    return list((await session.execute(select(MailMove).where(MailMove.id.in_(added)))).scalars())


async def put_back(session: AsyncSession, client: SecretsClient, move: MailMove) -> None:
    """Those still as Jess left them. Raises `NotPutBackError`."""
    connection = await read_row(session, move.connection_id)
    one = {"add": tuple(filter(None, (move.added,))), "remove": tuple(filter(None, (move.removed,)))}
    made = MailChange(ids=tuple(move.email_ids), **one)
    try:
        mail = await open_mail(session, client, connection.id, Permission.MAIL_ORGANIZE)
        there = await mail.places(move.email_ids)
        left = tuple(each for each, places in there.items() if is_so(made, places))
        if not left:
            return
        user_id = await require_user(session)
        name = connection_name(Provider(connection.provider), connection.id)
        claim = await _allowed(client, user_id, name, connection.space_id, made.reversed(left))
        allowed = client.for_effect(claim, Sent())
        await (await open_mail(session, allowed, connection.id, Permission.MAIL_ORGANIZE)).organize(made.reversed(left))
    except ProviderError, WriteError, EffectNotAllowedError, SecretsUnavailableError, VaultCannotOpenError:
        raise NotPutBackError from None


def is_so(change: MailChange, places: frozenset[str]) -> bool:
    """Whether an email in these places is as the change leaves it."""
    return places.issuperset(change.add) and places.isdisjoint(change.remove)


async def _allowed(client: SecretsClient, user_id: UUID, connection: str, space_id: UUID, change: MailChange) -> Claim:
    same: dict[str, Any] = {
        "action": MailAction.PUT_BACK,
        "target": change.target,
        "version": None,
        "digest": hashlib.sha256(change.model_dump_json().encode()).hexdigest(),
        "mail": change,
    }
    grant_id, expires_at = uuid.uuid7(), datetime.now(UTC) + _GOOD_FOR
    await client.keep_grant(Grant(id=grant_id, user=user_id, connection=connection, expires_at=expires_at, **same))
    asked = {"reaches_others": False, "undoable": True, "tainted": False, "answers_you": False}
    return Claim.model_validate({"space": space_id, "grant": grant_id} | same | asked)
