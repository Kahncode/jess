"""The text of an automatic reply, in your language and the way you write (D145, D207): one typed answer, without tools."""

from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict

from jess.assistant import assistant_name
from jess.commands.auto_reply.effects import ReplyText
from jess.commands.decisions.views import database_now
from jess.commands.mail_replies.drafting import drafter, in_another
from jess.commands.people.views import Channel
from jess.commands.runs.leases import HeldRun
from jess.commands.writing.drafting import how_to_write
from jess.commands.writing.languages import language_of
from jess.commands.writing.recipient import Recipient
from jess.settings import get_settings

_MINUTE = timedelta(minutes=1)


class _Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: ReplyText


class Wish(BaseModel):
    """`say`: what you want said, in your words. `now_says`: the reply to change. `language`: when you asked for one."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)
    connection_id: UUID
    space_id: UUID
    starts_at: datetime
    ends_at: datetime
    zone: ZoneInfo
    say: str | None = None
    now_says: str | None = None
    language: str | None = None


async def write_reply(held: HeldRun, wish: Wish) -> str:
    """Raises a `ModelCallError`."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415

    async with held.record.transaction() as session:
        name, today = await assistant_name(session, get_settings().data.root), await database_now(session)
    # For whoever writes: no one's own emails, and the part of your page for this account alone
    how = await how_to_write(held, Recipient(Channel.EMAIL, wish.connection_id), answers=False)
    first = wish.starts_at.astimezone(wish.zone)
    last = (wish.ends_at - _MINUTE).astimezone(wish.zone)
    told = (
        f"Today is {today.astimezone(wish.zone):%A %Y-%m-%d}.",
        f"The first day away is {first:%A %Y-%m-%d}, and the last one {last:%A %Y-%m-%d}.",
        f"The reply as it is:\n{wish.now_says}" if wish.now_says else "",
        f"What the user wants said:\n{wish.say}" if wish.say else "",
        f"Write it in the language `{wish.language}`." if wish.language else "",
    )
    language = wish.language or (language_of(wish.now_says) or None if wish.now_says else None)
    instructions = f"{prompt('write-auto-reply', name)}\n\n{how.instructions}"
    model = await drafter(held, wish.space_id)
    said = await structured(
        model, instructions, "\n\n".join(filter(None, told)), _Reply, lambda one: in_another(one.text, language)
    )
    return said.text
