"""The run that writes a reply you allowed: tainted, with one typed answer of a model and no tools (tech §1.3)."""

from sqlalchemy import select

from jess.commands.layer import CommandError
from jess.commands.mail_replies.kept import open_in
from jess.commands.mail_replies.offering import offer
from jess.commands.mail_replies.wanted import Wish
from jess.commands.mail_replies.writing import write_email
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import SortedEmail
from jess.providers.problems import ProviderError


@agent_job(name="mail.write_run")
async def write_reply(held: HeldRun) -> Outcome:
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands

    async with held.record.transaction() as session:
        query = select(EmailRow).join(SortedEmail, SortedEmail.email_id == EmailRow.id)
        email = (await session.execute(query.where(SortedEmail.reply_run_id == held.id))).scalar_one_or_none()
        if email is None:
            return Outcome(result=RunResult.SILENT, output="The email isn't there any more")
        draft = await open_in(session, email.connection_id, email.thread_id)
    try:
        effect = await write_email(held, Wish(connection_id=email.connection_id, email=email, draft=draft))
        if effect is None:
            return Outcome(result=RunResult.SILENT, output="The user edited the draft there is: it stays as it is")
        acted = await offer(held, effect)
    except (ProviderError, ModelCallError, CommandError) as error:
        why = str(error) if isinstance(error, CommandError) else "The mailbox couldn't be read"
        return Outcome(result=RunResult.FAILED, output=f"No reply was written. {why}")
    return Outcome(result=RunResult.DELIVER, output=f"Wrote a reply: {acted.state}")
