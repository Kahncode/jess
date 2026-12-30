"""
The turns at work in this process (tech §1.8): async tasks of the API, never jobs, so a chat waits for nothing.

A turn starts once what it answers is committed, and goes on whether anyone watches it or not. One cut with its process
leaves what it had said, and what you wrote meanwhile is answered when Jess is back.
"""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.instead import instruction_in, try_again_in
from jess.chat.store import add_message, close_lost, lock_chat, open_turn, touch, turn_at_work
from jess.chat.turn import Turn
from jess.chat.work_waiting import look_after_answer
from jess.commands.decisions.templates import PAYLOAD
from jess.commands.decisions.views import get_decision
from jess.commands.layer import CommandError
from jess.commands.runs.leases import HeldRun, hold
from jess.commands.runs.questions import Asked, answered, drop_questions, use_answer
from jess.commands.secrets.client import SecretsClient
from jess.db.agent import may_talk
from jess.db.agent_models import AgentKeyRow
from jess.db.chat_models import Chat, Message
from jess.db.database import Database, after_commit
from jess.db.fencing import RunStoppedError
from jess.db.pause import JessIsUpdatingError
from jess.db.time_models import Run
from jess.db.user import act_for_instance_user, require_user
from jess.jobs import Work
from jess.outside.markers import marked, new_mark
from shared.core.logging import get_logger

_TRY_AGAIN_SECONDS = 5


class Turns:
    def __init__(
        self,
        database: Database,
        secrets: SecretsClient,
        data: Path | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._database, self._secrets, self._data = database, secrets, data
        # Tests set theirs
        self.clock = clock
        self._tasks: dict[UUID, asyncio.Task[None]] = {}
        self._woken: dict[UUID, asyncio.Event] = {}
        self._news = asyncio.Event()

    async def start_after(self, session: AsyncSession, run_id: UUID | None) -> None:
        """Start the turn once the session's transaction is committed. Nothing for one at work already, or None."""
        if run_id is None or run_id in self._tasks:
            return
        user_id = await require_user(session)
        after_commit(session, lambda: self._start(user_id, run_id))

    def stop_after(self, session: AsyncSession, run_id: UUID) -> None:
        """Its run was stopped in this transaction: cut what it waits for too."""
        after_commit(session, lambda: self._cut(run_id))

    def wake_after(self, session: AsyncSession, run_id: UUID) -> None:
        after_commit(session, lambda: self._wake(run_id))

    async def card_closed(self, session: AsyncSession, decision_id: UUID) -> None:
        """
        A card was answered or dismissed: the turn that waits for it goes on.

        When that turn was cut with its process, your answer starts another, as if you had written it. So does a no to an
        approval that says what to do instead. Work the chat handed over goes on in the worker.
        """
        card = await get_decision(session, decision_id)
        if await look_after_answer(session, decision_id):
            return
        instead = await instruction_in(session, card) or await try_again_in(session, card)
        if instead is not None:
            await self.start_after(session, instead)
            return
        if card.about is None or not card.kind.startswith("runs."):
            return
        about = Asked.model_validate(card.about)
        if about.chat_id is None:
            return
        at_work, answer = await turn_at_work(session, about.chat_id), answered(card)
        if at_work == about.run_id:
            self.wake_after(session, about.run_id)
        elif answer is not None:
            chat = await lock_chat(session, about.chat_id)
            await close_lost(session, chat.id)
            title = PAYLOAD.validate_python(card.payload).title
            if chat.tainted:
                # A question asked after someone else's words may hold them
                title = marked(title, new_mark())
            await add_message(session, chat.id, f"{title} {answer.content['answer']}", answer.own_words)
            run_id = at_work or await open_turn(session, chat)
            await use_answer(session, decision_id, run_id or about.run_id)
            await touch(session, chat.id)
            await self.start_after(session, run_id)

    def news(self) -> asyncio.Event:
        """Set once any turn ended, or asked something: whoever waits looks again."""
        return self._news

    def _tell(self) -> None:
        self._news.set()
        self._news = asyncio.Event()

    async def idle(self) -> None:
        """Until no turn is at work."""
        while self._tasks:
            await asyncio.gather(*self._tasks.values())

    async def close(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        await self.idle()

    async def recover(self) -> None:
        """When the API starts: close the turns cut with the last one, and answer what was never read."""
        async with self._database.transaction() as session:
            if await act_for_instance_user(session) is None:
                return
            unread = exists().where(Message.chat_id == Chat.id, Message.author != "jess", Message.run_id.is_(None))
            replied = exists().where(Message.run_id == Run.id, Message.author == "jess")
            lost = exists().where(Run.chat_id == Chat.id, Run.status != "finished", ~replied)
            for chat_id in (
                (await session.execute(select(Chat.id).where(unread | lost).order_by(Chat.id))).scalars().all()
            ):
                chat = await lock_chat(session, chat_id)
                await close_lost(session, chat_id, nothing_runs=True)
                await self.start_after(session, await open_turn(session, chat))

    async def recover_when_possible(self) -> None:
        """An update holds writes back until it is found healthy (`jess.db.pause`)."""
        while True:
            try:
                await self.recover()
            except JessIsUpdatingError:
                await asyncio.sleep(_TRY_AGAIN_SECONDS)
            except Exception:  # noqa: BLE001 - chats still start; the next start tries again
                get_logger().exception("The chats' cut turns could not be closed")
                return
            else:
                return

    def _start(self, user_id: UUID, run_id: UUID) -> None:
        self._woken[run_id] = asyncio.Event()
        task = asyncio.create_task(self._take(user_id, run_id))
        self._tasks[run_id] = task

    def _cut(self, run_id: UUID) -> None:
        if (task := self._tasks.get(run_id)) is not None:
            task.cancel()

    def _wake(self, run_id: UUID) -> None:
        if (woken := self._woken.get(run_id)) is not None:
            woken.set()

    async def _take(self, user_id: UUID, run_id: UUID) -> None:
        work, following, chat_id = Work(self._database, user_id), None, None
        try:
            async with hold(work, self._secrets, run_id) as held:
                chat_id = held.chat_id
                if chat_id is not None:
                    following = await self._turn(held, chat_id)
        except asyncio.CancelledError:
            following = await self._leave(work, run_id, cut=True)
        except RunStoppedError, JessIsUpdatingError:
            following = await self._leave(work, run_id)
        except CommandError as error:
            # Its chat was deleted meanwhile
            get_logger().info("A turn ended with its chat", run=str(run_id), error=error.code)
        except Exception:  # noqa: BLE001 - it never started, or its end could not be written: the chat must not wait
            get_logger().exception("A turn could not be run", run=str(run_id))
            following = await self._leave(work, run_id)
        finally:
            self._tasks.pop(run_id, None)
            self._woken.pop(run_id, None)
            self._tell()
        if following is not None:
            self._start(user_id, following)

    async def _turn(self, held: HeldRun, chat_id: UUID) -> UUID | None:
        turn = Turn(held, chat_id, self._woken[held.id], self._data, self.clock, self._tell)
        try:
            return await turn.run()
        except RunStoppedError, JessIsUpdatingError, CommandError:
            raise
        except Exception:  # noqa: BLE001 - whatever stops it, the chat says so
            get_logger().exception("A turn failed", run=str(held.id))
            return await turn.fail()

    async def _leave(self, work: Work, run_id: UUID, *, cut: bool = False) -> UUID | None:
        """
        The turn was stopped, or this process ends: keep what it said. The next one, if it was stopped.

        One whose agent may no longer talk was stopped too, though nothing marked its run. `cut`: its task was cancelled,
        by Stop or by this process ending.
        """
        try:
            async with work.transaction() as session:
                query = select(Run.chat_id, Run.status, Run.agent_key_id).where(Run.id == run_id)
                chat_id, status, key_id = (await session.execute(query)).one()
                if chat_id is None:
                    return None
                chat = await lock_chat(session, chat_id)
                await close_lost(session, chat_id, nothing_runs=True)
                refused = key_id is not None and not may_talk(await session.get_one(AgentKeyRow, key_id))
                if status == "running" and not refused:
                    return None
                await drop_questions(session, run_id=run_id)
                # Nothing starts while this process ends: what is unread is answered when the API is back
                return None if cut and status == "running" else await open_turn(session, chat)
        except (JessIsUpdatingError, CommandError) as error:
            # Told when the API starts again, or its chat is gone
            get_logger().warning("A cut turn is not closed yet", run=str(run_id), error=type(error).__name__)
            return None
        except Exception:  # noqa: BLE001 - the database can't be reached: told when the API starts again
            get_logger().exception("A cut turn could not be closed", run=str(run_id))
            return None
