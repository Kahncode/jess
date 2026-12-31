"""
Deleting old backups in your bucket (tech §2.8): the approval that asks, and what its yes does.

The card is written from the action alone, and nothing is deleted without its yes. A yes waits 10 seconds, while Undo
is offered (features §9b), then `secrets` deletes: it refuses a backup the bucket's lock may hold and keeps what the
rest needs to be restored (`jess_secrets.cleanup`). A cleanup that stops asks again, saying why.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, Field
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import Beside, CleanupBeside
from jess.commands.decisions.effects import ActionRef
from jess.commands.decisions.kinds import AnyAnswer, ApprovalKind, CardWords, register_kind
from jess.commands.decisions.raising import RaiseApproval, approval
from jess.commands.decisions.templates import ApproveAnswer, ApprovePayload, Fact, PlainText
from jess.commands.decisions.views import DecisionView, database_now
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretNotFoundError
from jess.db.models import BackupCleanup, Decision
from jess.db.user import require_user
from jess.jobs import defer, defer_at, job
from jess.settings import get_settings
from shared.secrets_contract import Cleanup, CopyProblem

# One card, whatever the size
MATTER = "backups.size"
GB = 1_000_000_000
# As long as Undo is offered (web/src/shell/undo.tsx)
HOLD = timedelta(seconds=10)
# No answer means everything stays, and a larger size asks again: the card waits
CARD_KEPT = timedelta(days=365)
_WHY = {
    CopyProblem.REFUSED: "the bucket refused",
    CopyProblem.NO_ANSWER: "the bucket didn't answer",
    CopyProblem.LOCAL: "I couldn't go on: see the log of the secrets container",
}

Months = Annotated[int, Field(ge=1, le=12)]
Bytes = Annotated[int, Field(ge=0)]


class CleanupNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such cleanup of your backups")


def size_text(size: int) -> str:
    """As the app writes a size: "4.6 GB", "5 GB", "320 MB"."""
    if size < GB:
        return f"{size / 1_000_000:.0f} MB"
    return f"{size / GB:.1f}".removesuffix(".0") + " GB"


class DeleteOldBackups(Command[UUID]):
    """The card's yes: the backups of this bucket from before this moment go, once Undo is no longer offered."""

    command = "backups.delete_old"
    secret_id: UUID
    bucket: PlainText
    # In the home time zone: the card says its day
    before: AwareDatetime
    months: Months
    count: Annotated[int, Field(ge=1)]
    frees_bytes: Bytes
    size_bytes: Bytes
    weekly_bytes: Bytes
    limit_gb: Annotated[int, Field(ge=1)]
    # Why the last try stopped, and how many there were
    problem: str | None = None
    tries: Annotated[int, Field(ge=0)] = 0

    @property
    def ask_again_bytes(self) -> int:
        """The size at which a no is asked about again: the next tenth of the limit."""
        tenth = self.limit_gb * GB // 10
        return (self.size_bytes // tenth + 1) * tenth

    async def apply(self, session: AsyncSession) -> Done[UUID]:
        cleanup_id, at = uuid.uuid7(), await database_now(session) + HOLD
        await session.execute(
            insert(BackupCleanup).values(
                id=cleanup_id,
                user_id=await require_user(session),
                secret_id=self.secret_id,
                before=self.before,
                count=self.count,
                state="waiting",
                not_before=at,
            )
        )
        await defer_at(session, at, delete_old, cleanup_id=str(cleanup_id))
        return Done(f"Deleting {_backups(self.count)}", cleanup_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(
            secret_id=uuid.uuid7(),
            bucket="jess-backups",
            before=datetime(2026, 11, 23, tzinfo=UTC),
            months=1,
            count=318,
            frees_bytes=3_900_000_000,
            size_bytes=4_600_000_000,
            weekly_bytes=90_000_000,
            limit_gb=5,
        )


class MoveCleanup(Command[None]):
    """How a cleanup goes on. From `running`, its yes can't be undone any more."""

    command = "backups.move_cleanup"
    cleanup_id: UUID
    state: Literal["running", "done", "failed"]
    problem: str | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        statement = update(BackupCleanup).where(BackupCleanup.id == self.cleanup_id).values(state=self.state)
        count = (await session.execute(statement.returning(BackupCleanup.count))).scalar_one_or_none()
        if count is None:
            raise CleanupNotFoundError
        said = {
            "running": f"Started deleting {_backups(count)} from your bucket",
            "done": f"Deleted {_backups(count)} from your bucket",
            "failed": f"Stopped deleting old backups: {self.problem}",
        }
        return Done(said[self.state], None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        yes = await execute(session, await DeleteOldBackups.example(session), actor=Actor.YOU)
        return cls(cleanup_id=yes.value, state="running")


def _backups(count: int) -> str:
    return f"{count} old backup{'' if count == 1 else 's'}"


class CleanupKind(ApprovalKind):
    name = "backups.delete_old"
    words = CardWords.OURS
    this_week = True
    undated = "The backups go on, over the limit you set, until you say yes"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, DeleteOldBackups):
            msg = f"{self.name} approves deleting old backups"
            raise TypeError(msg)
        kept = "The last month" if action.months == 1 else f"The last {action.months} months"
        facts = [
            Fact(label="Bucket", value=action.bucket),
            Fact(label="Deletes", value=f"Backups before {action.before:%d/%m/%y}, {action.count} of them"),
            Fact(label="Frees", value=size_text(action.frees_bytes)),
            Fact(label="Keeps", value=f"{kept}. Change it to keep more if something looked wrong lately"),
            Fact(label="Uses now", value=f"{size_text(action.size_bytes)} of your {action.limit_gb} GB limit"),
        ]
        warning = f"I tried, and {action.problem}. Some may be gone already." if action.problem else None
        return ApprovePayload(
            title="Delete old backups", facts=facts, warning=warning, yes_label="Delete them", no_label="Don't delete"
        )

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        asked = await action_of(session, card.id)
        if asked is None or not isinstance(answer, ApproveAnswer) or answer.approved:
            return None
        return f"Kept. I ask again at {size_text(asked.ask_again_bytes)}."

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:
        if (asked := await action_of(session, card.id)) is None:
            return None
        return CleanupBeside(
            size_bytes=asked.size_bytes,
            limit_gb=asked.limit_gb,
            ask_again_bytes=asked.ask_again_bytes,
            weekly_bytes=asked.weekly_bytes,
            months=asked.months,
        )


KIND = register_kind(CleanupKind())


async def action_of(session: AsyncSession, decision_id: UUID) -> DeleteOldBackups | None:
    """What a card about old backups asks for; None for any other card."""
    row = await session.get(Decision, decision_id)
    action = ActionRef.model_validate(row.action).build() if row and row.action else None
    return action if isinstance(action, DeleteOldBackups) else None


async def last_card(session: AsyncSession) -> Decision | None:
    statement = select(Decision).where(Decision.matter_key == MATTER).order_by(Decision.created_at.desc()).limit(1)
    return (await session.execute(statement)).scalar_one_or_none()


async def ask(session: AsyncSession, action: DeleteOldBackups) -> RaiseApproval:
    """The command that asks for this cleanup, in the place of the card open."""
    expires_at = await database_now(session) + CARD_KEPT
    return approval(KIND, action, matter_key=MATTER, expires_at=expires_at)


async def under_way(session: AsyncSession) -> BackupCleanup | None:
    """The cleanup you said yes to that hasn't ended, locked."""
    statement = select(BackupCleanup).where(BackupCleanup.state.in_(("waiting", "running")))
    return (await session.execute(statement.order_by(BackupCleanup.id).limit(1).with_for_update())).scalar_one_or_none()


async def go_on(session: AsyncSession, secrets: SecretsClient, row: BackupCleanup) -> None:
    """
    Have `secrets` delete, and record how it ended. A long one ends later: the size watch asks again after each copy.

    One still waiting past its time, as after a crash, is started again.
    """
    if row.state == "waiting":
        if row.not_before <= await database_now(session):
            await defer(session, delete_old, cleanup_id=str(row.id))
        return
    asked = Cleanup(user=await require_user(session), secret_id=row.secret_id, before=row.before)
    again = True
    try:
        ended = await secrets.delete_old_backups(asked)
        if ended.running:
            return
        problem = _WHY[ended.problem] if ended.problem else None
    except SecretNotFoundError:
        problem, again = "the bucket was replaced", False
    except CommandError:
        problem = "my vault didn't answer"
    state = "failed" if problem else "done"
    await execute(session, MoveCleanup(cleanup_id=row.id, state=state, problem=problem), actor=Actor.JESS)
    card = await last_card(session)
    if problem and again and card and (action := await action_of(session, card.id)):
        tried = action.model_copy(update={"problem": problem, "tries": action.tries + 1})
        await execute(session, await ask(session, tried), actor=Actor.JESS)


@job(name="backups.delete_old")
async def delete_old(session: AsyncSession, cleanup_id: str) -> None:
    """Nothing when the yes was undone. Otherwise it is marked running and committed first: only then does it delete."""
    statement = select(BackupCleanup).where(BackupCleanup.id == UUID(cleanup_id)).with_for_update()
    row = (await session.execute(statement)).scalar_one_or_none()
    if row is None or row.state not in {"waiting", "running"}:
        return
    if row.state == "waiting":
        await execute(session, MoveCleanup(cleanup_id=row.id, state="running"), actor=Actor.JESS)
        await defer(session, delete_old, cleanup_id=cleanup_id)
        return
    secrets = SecretsClient(get_settings().secrets)
    try:
        await go_on(session, secrets, row)
    finally:
        await secrets.close()
