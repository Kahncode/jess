"""
The question cards of agents' runs (features §9b, tech §4.1): choose, confirm or fill in, written by a model.

An approval isn't one of them: code writes it from the real action. A card says which run asked, and once a run went on
with the answer, which: undoing the answer is then refused, as the card changed since.
"""

from dataclasses import dataclass
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import ColumnElement, String, cast, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from jess.commands.decisions.answering import AnswerDecision, DismissDecision
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.task_work import WorkBeside
from jess.commands.decisions.templates import (
    ANSWER,
    PAYLOAD,
    ChooseAnswer,
    ChoosePayload,
    ConfirmAnswer,
    ConfirmPayload,
    FillInAnswer,
    Option,
    QuestionPayload,
    Template,
)
from jess.commands.decisions.views import Answered, DecisionState, DecisionView, database_now, get_decision
from jess.commands.keys import KeyInAnswerError
from jess.commands.layer import Actor, Command, CommandError, Done, Executed, execute
from jess.commands.runs.leases import RunKind
from jess.commands.runs.parking import UNDO_FOR, resume_run
from jess.commands.secrets.client import SecretsClient
from jess.db.models import Decision
from jess.db.time_models import Run
from jess.jobs import defer_at
from jess.parsing.keys import find_keys


class Asked(BaseModel):
    """What a card keeps: the run that asked, and the one that went on with the answer."""

    model_config = ConfigDict(frozen=True)
    run_id: UUID
    # Of a chat: its turn waits for the answer
    chat_id: UUID | None = None
    used_by: UUID | None = None
    # Of work on a task: it is done, and only this choice is left
    ready: bool = False


@dataclass(frozen=True)
class Answer:
    run_id: UUID
    used: bool
    # As the model reads it
    content: dict[str, Any]
    # What you typed. Empty for a choice: a run wrote what it says
    own_words: str


def words(payload: object, answer: object) -> str | None:
    """The answer as its card says it."""
    if isinstance(payload, ChoosePayload) and isinstance(answer, ChooseAnswer):
        return next((each.label for each in payload.options if each.key == answer.option), None)
    if isinstance(payload, ConfirmPayload) and isinstance(answer, ConfirmAnswer):
        return payload.yes_label if answer.confirmed else payload.no_label
    return answer.value if isinstance(answer, FillInAnswer) else None


def answered(card: Decision) -> Answer | None:
    """Your answer to a run's card; None: it has none, or isn't one."""
    if card.kind not in _NAMES or card.state != DecisionState.ANSWERED:
        return None
    about = Asked.model_validate(card.about)
    answer = ANSWER.validate_python(card.answer)
    said = words(PAYLOAD.validate_python(card.payload), answer)
    own_words = answer.value if isinstance(answer, FillInAnswer) else ""
    return Answer(about.run_id, about.used_by is not None, {"answer": said}, own_words)


class _Question(DecisionKind):
    words = CardWords.RUN
    undated = "Its run says when it needs an answer, if at all, and waits until then"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        return f"{card.payload.title} {words(card.payload, answer)}"

    async def carry_out(
        self,
        session: AsyncSession,
        client: SecretsClient,  # noqa: ARG002
        card: DecisionView,
        answer: AnyAnswer,
    ) -> Executed[Answered] | None:
        """A key never goes in an answer, which a model reads (D96). A run that ended goes on in 10 seconds (D94)."""
        if isinstance(answer, FillInAnswer) and find_keys(answer.value):
            raise KeyInAnswerError
        row = await get_decision(session, card.id)
        if Asked.model_validate(row.about).chat_id is None:
            now = await database_now(session)
            at = {"decision_id": str(card.id), "answered_at": now.isoformat()}
            await defer_at(session, now + UNDO_FOR, resume_run, **at)
        return None

    async def beside(self, session: AsyncSession, card: DecisionView) -> WorkBeside | None:
        """Of a run that works on a task."""
        from jess.commands.item_work.views import work_beside  # noqa: PLC0415 - work on tasks asks these questions

        about = Asked.model_validate((await get_decision(session, card.id)).about)
        on_task = select(Run.item_id).where(Run.id == about.run_id, Run.kind == RunKind.AGENT)
        item_id = await session.scalar(on_task)
        return None if item_id is None else await work_beside(session, item_id, "ready" if about.ready else "asks")


class RunChoose(_Question):
    name = "runs.choose"
    template = Template.CHOOSE


class RunConfirm(_Question):
    name = "runs.confirm"
    template = Template.CONFIRM


class RunFillIn(_Question):
    name = "runs.fill_in"
    template = Template.FILL_IN


_KINDS = {kind.template: register_kind(kind) for kind in (RunChoose(), RunConfirm(), RunFillIn())}
_NAMES = frozenset(kind.name for kind in _KINDS.values())
# Other kinds shown in the chat their `about` names, which no turn waits for: each adds itself
BY_ITSELF: set[str] = set()


def question(payload: QuestionPayload, about: Asked, matter_key: str, **more: Any) -> RaiseDecision:  # noqa: ANN401
    """The command that asks it. `more`: the card's item and its time to decide by."""
    kind = _KINDS[payload.template].name
    kept = about.model_dump(mode="json")
    return RaiseDecision(kind=kind, matter_key=matter_key, payload=payload, about=kept, **more)


def asked_by(run_id: UUID | InstrumentedAttribute[UUID]) -> ColumnElement[bool]:
    """The card is a question of this run."""
    return Decision.kind.in_(_NAMES) & (Decision.about["run_id"].astext == cast(run_id, String))


async def drop_questions(session: AsyncSession, *, run_id: UUID | None = None, chat_id: UUID | None = None) -> None:
    """Close what the run, or the chat, asked and nobody answered: it no longer waits."""
    asked = (
        Decision.about["run_id"].astext == str(run_id) if run_id else Decision.about["chat_id"].astext == str(chat_id)
    )
    kinds = _NAMES if run_id else _NAMES | BY_ITSELF
    query = select(Decision).where(Decision.kind.in_(kinds), Decision.state == DecisionState.OPEN, asked)
    for card in (await session.execute(query)).scalars().all():
        await execute(session, DismissDecision(decision_id=card.id, version=card.version), actor=Actor.SYSTEM)


def asked_in(chat_id: UUID) -> ColumnElement[bool]:
    """The card is a question of the chat's turns, or one Jess asks there by itself."""
    return Decision.kind.in_(_NAMES | BY_ITSELF) & (Decision.about["chat_id"].astext == str(chat_id))


async def open_question(session: AsyncSession, chat_id: UUID) -> UUID | None:
    """What the chat's turn asks, or what Jess asks there by itself once it replied."""
    return await _open(session, asked_in(chat_id))


async def open_question_of(session: AsyncSession, run_id: UUID) -> UUID | None:
    return await _open(session, Decision.kind.in_(_NAMES) & (Decision.about["run_id"].astext == str(run_id)))


async def _open(session: AsyncSession, asked: ColumnElement[bool]) -> UUID | None:
    query = select(Decision.id).where(Decision.state == DecisionState.OPEN, asked)
    return (await session.execute(query.order_by(Decision.id.desc()).limit(1))).scalar_one_or_none()


class AnswerUsedError(CommandError):
    code = "answer_used"

    def __init__(self) -> None:
        super().__init__("I already went on with this answer")


class UseAnswer(Command[None]):
    """A run goes on with the answer: from now on, it can't be taken back."""

    command = "runs.use_answer"
    decision_id: UUID
    run_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        card = await get_decision(session, self.decision_id, lock=True)
        answer = answered(card)
        if answer is None or answer.used:
            raise AnswerUsedError
        about = Asked.model_validate(card.about).model_copy(update={"used_by": self.run_id})
        values = {"about": about.model_dump(mode="json"), "version": Decision.version + 1}
        await session.execute(update(Decision).where(Decision.id == card.id).values(**values))
        return Done("Went on with your answer", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        run_id = UUID(int=1)
        options = [Option(key="thursday", label="Thursday"), Option(key="friday", label="Friday")]
        payload = ChoosePayload(title="Which day?", options=options)
        now = await database_now(session)
        asked = question(payload, Asked(run_id=run_id), f"run:{now.isoformat()}")
        card = (await execute(session, asked, actor=Actor.JESS)).value
        assert card is not None  # noqa: S101 - a new matter is always raised
        answer = AnswerDecision(decision_id=card.id, version=card.version, answer=ChooseAnswer(option="friday"))
        await execute(session, answer, actor=Actor.YOU)
        return cls(decision_id=card.id, run_id=UUID(int=2))


async def use_answer(session: AsyncSession, decision_id: UUID, run_id: UUID) -> None:
    await execute(session, UseAnswer(decision_id=decision_id, run_id=run_id), actor=Actor.SYSTEM)
