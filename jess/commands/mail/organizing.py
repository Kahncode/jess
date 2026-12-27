"""
Archiving and labelling what a run read (features §14): offered only when the account allows it (D141).

Each is an effect on several emails at once (`organizing_effects`), so it asks with one card, or goes by your rule.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.views import read_row, vault_name
from jess.commands.effects.actions import EffectFailedError
from jess.commands.effects.deciding import rules_of
from jess.commands.effects.doing import act
from jess.commands.effects.requesting import DeclinedError, RequestEffect
from jess.commands.mail.moves import is_so
from jess.commands.mail.opening import open_mail
from jess.commands.mail.organizing_effects import MOST_SHOWN, ArchiveEmails, LabelEmails
from jess.commands.runs.leases import HeldRun
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow
from jess.providers.mail import MailProvider
from jess.providers.problems import PermissionMissingError, ProviderError
from shared.core.logging import get_logger
from shared.effect_contract import Level
from shared.mail_contract import INBOX, MOST_ORGANIZED, MailChange
from shared.sign_in_contract import Permission

_MOST_LABELS = 50
_SHOWN_LENGTH = 200


@dataclass(frozen=True)
class OwnLabel:
    external_id: str
    name: str


async def own_labels(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> list[OwnLabel]:
    """The labels you made that Jess may put on an email, none while the account doesn't allow it. A `ProviderError`."""
    try:
        mail = await open_mail(session, client, connection_id, Permission.MAIL_ORGANIZE)
        labels = await mail.own_labels()
    except PermissionMissingError:
        return []
    named = sorted(labels.items(), key=lambda each: each[1].casefold())
    return [OwnLabel(label_id, name) for label_id, name in named][:_MOST_LABELS]


async def acts_alone(session: AsyncSession, connection_id: UUID, action: Literal["mail.archive", "mail.label"]) -> bool:
    """A rule of yours lets it go without a card."""
    connection = await read_row(session, connection_id)
    asked = vault_name(connection), action, connection.space_id, None
    return any(
        (rule.connection, rule.action, rule.space, rule.recipient) == asked and rule.level is not Level.ASK
        for rule in (await rules_of(session)).values()
    )


async def organize(
    held: HeldRun,
    connection_id: UUID,
    *,
    archive: Sequence[UUID] = (),
    label: Mapping[str, Sequence[UUID]] | None = None,
) -> None:
    """
    Archive these emails, and put labels on those, or ask you. Nothing while the account doesn't allow it.

    `label`: the emails of each label, by its id at the provider. What can't be done now is left, and never tried again.
    """
    label = {key: each for key, each in (label or {}).items() if each}
    if not archive and not label:
        return
    try:
        await _organize(held, connection_id, archive, label)
    except PermissionMissingError:
        return
    except ProviderError as error:
        get_logger().warning("Emails could not be organized", run=str(held.id), problem=error.problem)


async def _organize(
    held: HeldRun, connection_id: UUID, archive: Sequence[UUID], label: Mapping[str, Sequence[UUID]]
) -> None:
    async with held.record.transaction() as session:
        connection = await read_row(session, connection_id)
        query = select(EmailRow).where(
            EmailRow.connection_id == connection_id,
            EmailRow.id.in_({*archive, *(e for each in label.values() for e in each)}),
        )
        rows = {row.id: row for row in (await session.execute(query)).scalars()}
        mail = await open_mail(session, held.client, connection_id, Permission.MAIL_ORGANIZE)
    names = await mail.own_labels() if label else {}
    # Labels first, so that a yes to archiving never hides what a label is for
    for label_id, ids in label.items():
        if label_id in names:
            wanted = [rows[each] for each in dict.fromkeys(ids) if each in rows]
            for some in await _left(mail, wanted, add=(label_id,)):
                await _act(
                    held, LabelEmails(**_shared(connection, some), label_id=label_id, label_name=names[label_id])
                )
    for some in await _left(mail, [rows[each] for each in dict.fromkeys(archive) if each in rows], remove=(INBOX,)):
        await _act(held, ArchiveEmails(**_shared(connection, some)))


async def _left(
    mail: MailProvider, rows: Sequence[EmailRow], *, add: tuple[str, ...] = (), remove: tuple[str, ...] = ()
) -> list[Sequence[EmailRow]]:
    """Those there is something to do to, as many together as one write takes."""
    if not rows:
        return []
    there = await mail.places([each.external_id for each in rows])
    change = MailChange(ids=(rows[0].external_id,), add=add, remove=remove)
    left = [each for each in rows if each.external_id in there and not is_so(change, there[each.external_id])]
    return [left[at : at + MOST_ORGANIZED] for at in range(0, len(left), MOST_ORGANIZED)]


def _shared(connection: Connection, rows: Sequence[EmailRow]) -> dict[str, Any]:
    return {
        "connection": vault_name(connection),
        "connection_id": connection.id,
        "space_id": connection.space_id,
        "account": connection.name[:_SHOWN_LENGTH],
        "email_ids": tuple(each.external_id for each in rows),
        "shown": tuple(_line(each) for each in rows[:MOST_SHOWN]),
    }


def _line(row: EmailRow) -> str:
    who = row.sender_name or row.sender or "Nobody named"
    return f"{who}: {row.subject or 'no subject'}"[:_SHOWN_LENGTH].strip()


async def _act(held: HeldRun, effect: ArchiveEmails | LabelEmails) -> None:
    try:
        await act(held.work(frozenset({RequestEffect.command})), held.client, effect)
    except DeclinedError, EffectFailedError:
        get_logger().info("Emails were left as they are", run=str(held.id), action=effect.action)
