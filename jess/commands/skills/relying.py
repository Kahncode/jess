"""
Before a routine or an effect relies on a skill (tech §4.6): its recorded example, checked once for each version.

A model without tools follows the skill on the example's input, and code compares its typed answer with the one it must
give. A skill without an example, or whose example fails, isn't used there. A chat may read one at once: it is held back
only once the chat wants an effect.
"""

from uuid import UUID, uuid7

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun
from jess.commands.skills.recorded import content_of
from jess.commands.skills.uses import rows_named, used_by_run
from jess.db.fencing import fence_of
from jess.db.skill_models import SkillCheck
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.settings import get_settings
from jess.skills.examples import read_example
from jess.skills.written import Content


class SkillNotReadyError(CommandError):
    """A routine or an effect can't rely on it: go on without it, or mend it."""

    code = "skill_not_ready"

    def __init__(self, name: str, why: str) -> None:
        super().__init__(f"The skill {name} can't be used for this: {why}")


NO_EXAMPLE = "it has no recorded example. Write one with skills_write, then read it again"
FAILED = "its recorded example doesn't come out as it must. Mend it with skills_write, or go on without it"
_CHANGED = "it changed since you read it. Read it again first"
_UNCHECKED = "its recorded example wasn't checked. Read it again first"


async def passed(session: AsyncSession, digest: str) -> bool | None:
    """None: it was never checked."""
    query = select(SkillCheck.passed).where(SkillCheck.digest == digest)
    return (await session.execute(query)).scalar_one_or_none()


async def note_check(session: AsyncSession, digest: str, *, came_out: bool) -> None:
    row = {"id": uuid7(), "user_id": await require_user(session), "digest": digest, "passed": came_out}
    await session.execute(insert(SkillCheck).values(**row).on_conflict_do_nothing())


async def check(held: HeldRun, name: str, content: Content) -> None:
    """`SkillNotReadyError` unless this version's example passes. No transaction is open meanwhile."""
    async with held.record.transaction() as session:
        known = await passed(session, content.digest)
    if known is None:
        if content.example is None:
            raise SkillNotReadyError(name, NO_EXAMPLE)
        known = await _comes_out(held, name, content, content.example)
        async with held.record.transaction() as session:
            await note_check(session, content.digest, came_out=known)
    if not known:
        raise SkillNotReadyError(name, FAILED)


async def _comes_out(held: HeldRun, name: str, content: Content, recorded: str) -> bool:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.ai.failures import InvalidOutputError, ModelCallError  # noqa: PLC0415

    example, user_id = read_example(recorded), held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    async with held.record.transaction() as session:
        told = prompt("skill-example", await assistant_name(session, get_settings().data.root))
    # The model of the conversations and the routines that will follow it
    purpose = Purpose(Role.CHAT, item_id=held.item_id, routine=held.routine, run_id=held.id)
    try:
        model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
        answer = await structured(model, f"{told}\n\n{content.text}", example.given, example.answers())
    except InvalidOutputError:
        return False
    except ModelCallError as error:
        # Nobody knows: it isn't used now, and is checked the next time
        raise SkillNotReadyError(name, f"its recorded example couldn't be checked now. {error}") from error
    return not example.wrong(answer)


async def ready_for_effects(held: HeldRun) -> None:
    """Before a run asks for an effect: the skills it read are checked now, those of its chat before it too."""
    async with held.record.transaction() as session:
        used = await used_by_run(session, held.id, held.about_chat_id)
        rows = await rows_named(session, used)
        ready = {name for name in rows if used[name].digest and await passed(session, str(used[name].digest))}
    for name, row in rows.items():
        if name in ready:
            continue
        if used[name].digest != (content := content_of(row)).digest:
            raise SkillNotReadyError(name, _CHANGED)
        await check(held, name, content)


async def refuse_unchecked(session: AsyncSession) -> None:
    """In the transaction that would begin an effect, or ask for it: whatever its tool did, nothing unchecked is behind it."""
    if (fence := fence_of(session)) is None:
        return
    used = await used_by_run(session, fence.run_id, await _chat_of(session, fence.run_id))
    for name in await rows_named(session, used):
        digest = used[name].digest
        if digest is None or not await passed(session, digest):
            raise SkillNotReadyError(name, _UNCHECKED)


async def _chat_of(session: AsyncSession, run_id: UUID) -> UUID | None:
    """Its own, or the one that handed it its work: what that one read is behind the task it gave."""
    chat = select(func.coalesce(Run.chat_id, Run.works_for_id)).where(Run.id == run_id)
    return (await session.execute(chat)).scalar_one_or_none()
