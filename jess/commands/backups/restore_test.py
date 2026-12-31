"""
The monthly restore test (tech §2.8, D64): what each one found, and the card of one that failed.

The host tools restore your bucket's last backup into a container that is thrown away, and report what they found until
Jess has it. Each is recorded once, by its id. A failed one raises one card, which stays until a test passes.
"""

from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints, model_validator
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.answering import DismissDecision
from jess.commands.decisions.beside import Beside, FailureBeside
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView
from jess.commands.layer import Actor, Command, execute, record_entry, record_failure
from jess.commands.runs.cards import as_markdown, day
from jess.db.backup_models import RestoreTest
from jess.db.models import Decision
from jess.db.notification_models import NotificationKind
from jess.db.user import require_user

MATTER = "backups.restore_test"
# The answer that opens Settings, Backups, and leaves the card open (web/src/routes/inbox/card.tsx)
SEE_BACKUPS, LEAVE = "see_backups", "leave"


class RestoreTestFailed(DecisionKind):
    name = "backups.restore_test"
    template = Template.CHOOSE
    words = CardWords.OURS
    notifies = NotificationKind.FAILURE

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:  # noqa: ARG002
        """Since when it fails, and what the last test found, behind Show work."""
        newest_first = RestoreTest.happened_at.desc()
        passed = (
            await session.scalars(
                select(RestoreTest.happened_at).where(RestoreTest.outcome == "passed").order_by(newest_first).limit(1)
            )
        ).first()
        failed = select(RestoreTest).where(RestoreTest.outcome == "failed").order_by(newest_first)
        if passed is not None:
            failed = failed.where(RestoreTest.happened_at > passed)
        rows = (await session.scalars(failed)).all()
        if not rows:
            return None
        return FailureBeside(
            since=rows[-1].happened_at,
            tries=len(rows),
            last_at=rows[0].happened_at,
            next_at=None,
            last_worked_at=passed,
            work=rows[0].reason,
        )


register_kind(RestoreTestFailed())


class ReportedRestoreTest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    outcome: Literal["passed", "failed"]
    reason: Annotated[str, StringConstraints(min_length=1, max_length=2000)] | None = None
    happened_at: AwareDatetime

    @model_validator(mode="after")
    def _says_why(self) -> Self:
        if (self.outcome == "failed") != (self.reason is not None):
            msg = "A failed test, and no other, says why"
            raise ValueError(msg)
        return self


class RestoreTestView(BaseModel):
    outcome: Literal["passed", "failed"]
    at: AwareDatetime


async def _last(session: AsyncSession) -> RestoreTest | None:
    statement = select(RestoreTest).order_by(RestoreTest.happened_at.desc(), RestoreTest.id.desc()).limit(1)
    return (await session.scalars(statement)).first()


async def last_restore_test(session: AsyncSession) -> RestoreTestView | None:
    row = await _last(session)
    return RestoreTestView.model_validate({"outcome": row.outcome, "at": row.happened_at}) if row else None


async def record_restore_test(session: AsyncSession, result: ReportedRestoreTest) -> bool:
    """Record the result, once: False when it was recorded already."""
    if (await session.execute(select(RestoreTest.id).where(RestoreTest.id == result.id))).first():
        return False
    if result.reason is None:
        summary = "Restored your bucket's last backup as a test, and checked it"
        change_set_id = await record_entry(session, actor=Actor.SYSTEM, summary=summary)
    else:
        summary = "The test of your bucket's last backup failed"
        change_set_id = await record_failure(session, actor=Actor.SYSTEM, summary=summary, failure=result.reason)
    values = result.model_dump() | {"user_id": await require_user(session), "change_set_id": change_set_id}
    await session.execute(insert(RestoreTest).values(values))
    newest = await _last(session)
    if newest is not None and newest.id == result.id:  # an older one, sent late, changes no card
        await _follow(session, result)
    return True


async def _follow(session: AsyncSession, result: ReportedRestoreTest) -> None:
    if result.reason is not None:
        await execute(session, await _card(session, result), actor=Actor.JESS)
        return
    statement = select(Decision).where(Decision.matter_key == MATTER, Decision.state == DecisionState.OPEN)
    if (card := (await session.execute(statement)).scalar_one_or_none()) is not None:
        await execute(session, DismissDecision(decision_id=card.id, version=card.version), actor=Actor.SYSTEM)


async def _card(session: AsyncSession, result: ReportedRestoreTest) -> RaiseDecision:
    line = (
        f"The test of {await day(session, result.happened_at)} failed. If the server were lost now, your bucket might "
        "not bring everything back. To test again, run `sudo jess restore --test` on your server."
    )
    return RaiseDecision(
        kind=RestoreTestFailed.name,
        matter_key=MATTER,
        material=str(result.id),
        payload=ChoosePayload(
            title="I can't restore the backup in your bucket",
            line=as_markdown(line),
            options=[
                Option(key=SEE_BACKUPS, label="See your backups"),
                Option(key=LEAVE, label="Leave it until the next test"),
            ],
        ),
        # Under Today, as any failure
        decide_by=result.happened_at,
    )
