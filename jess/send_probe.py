"""
`python -m jess send-probe`: whether each mailbox's token could send mail, and whether you chose that (tech §1.18).

For `jess doctor --security` on the host, as JSON on the last line: a list, empty when no account has mail. An account
is named by its kind, never by its address.
"""

import json
from typing import TextIO

from sqlalchemy import select

from jess.commands.mail.setup import probe
from jess.commands.secrets.accounts import account_label
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection
from jess.db.database import Database
from jess.db.user import act_for_instance_user
from jess.settings import JessSettings
from shared.core.event_loop import run


async def _probe_all(settings: JessSettings) -> list[dict[str, str | bool]]:
    database, client = Database(settings.database), SecretsClient(settings.secrets)
    try:
        return await probe_mailboxes(database, client)
    finally:
        await client.close()
        await database.close()


async def probe_mailboxes(database: Database, client: SecretsClient) -> list[dict[str, str | bool]]:
    async with database.transaction() as session:
        if await act_for_instance_user(session) is None:
            return []
        query = select(Connection).where(Connection.mail, Connection.account_id.is_not(None))
        rows = (await session.execute(query.order_by(Connection.created_at, Connection.id))).scalars().all()
        return [
            {
                "account": account_label(row.provider, row.kind),
                "chosen": row.mail_send,
                "can_send": await probe(session, client, row),
            }
            for row in rows
        ]


def print_send_probe(settings: JessSettings, out: TextIO) -> int:
    out.write(json.dumps(run(_probe_all(settings))) + "\n")
    return 0
