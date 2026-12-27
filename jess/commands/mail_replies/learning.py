"""What you changed in a draft of Jess's before it left, for your page on how you write (features §14, D145)."""

from sqlalchemy import select

from jess.commands.effects.emails import EmailTold
from jess.commands.layer import CommandError
from jess.commands.mail_replies.kept import note
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.writing.corrections import Edit, learn_from_edit
from jess.db.mail_models import MailDraftRow


@agent_job(name="mail.learn_run")
async def learn(held: HeldRun) -> Outcome:
    """Neither text is kept once it was read, or couldn't be."""
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands

    async with held.record.transaction() as session:
        mine = select(MailDraftRow).where(MailDraftRow.run_id == held.id, MailDraftRow.state == "sent")
        row = (await session.execute(mine)).scalar_one_or_none()
        if row is None or row.shown is None or row.part_id is None:
            return Outcome(result=RunResult.SILENT, output="Nothing to learn from")
        edit = Edit(str(row.id), row.part_id, row.wrote, EmailTold.model_validate(row.shown).text)
        await note(session, row.id, wrote="", shown=None)
    try:
        await learn_from_edit(held, edit)
    except (ModelCallError, CommandError) as error:
        return Outcome(result=RunResult.FAILED, output=f"An edit couldn't be read: {type(error).__name__}")
    return Outcome(result=RunResult.SILENT, output="Read what the user changed in a draft")
