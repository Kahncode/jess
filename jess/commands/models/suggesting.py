"""
The cards that suggest a change of model (D160). Your answer changes the model, never Jess.

One is for a better or cheaper model, once a month; the other, for what takes the place of yours when it ends.

The model's name is the provider's: it is only ever text (`PlainText`), never in the Markdown of the card's line.
"""

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any, Self
from uuid import UUID

from sqlalchemy import literal, select, union_all, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import Beside
from jess.commands.decisions.better_model import ModelBeside, ModelSide
from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView, database_now
from jess.commands.followers import follow_tables
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.models.choosing import PickModels, replace_in
from jess.commands.models.picks import Pick, chosen_models
from jess.commands.models.prices import examples
from jess.commands.models.roles import WORDS, Role
from jess.commands.runs.cards import day_words
from jess.db.model_models import EmbeddingModel, ModelPrice, SpeechModel
from jess.db.models import Decision
from shared.models_contract import Place

USE, KEEP = "use", "keep"
BETTER, ENDING = "models.better", "models.ending"
# Of a name, in a title of at most 120 characters
_NAME_LENGTH = 70
_SLOTS = ("main", "cheap")
# The evening before a model ends
_DECIDE_BY = time(18)


class NotAboutModelsError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("This card doesn't suggest a model")


class ModelChangedSinceError(CommandError):
    code = "model_changed_since"

    def __init__(self) -> None:
        super().__init__("You picked another model since, so this one no longer takes its place")


def _said(name: str) -> str:
    return name if len(name) <= _NAME_LENGTH else f"{name[: _NAME_LENGTH - 1]}…"


def _pick(side: ModelSide) -> Pick:
    return Pick(place=side.place, model=side.model)


def _for(slot: str) -> str:
    """After a model's name: "as your main model", "for drafting"."""
    return f"as your {slot} model" if slot in _SLOTS else f"for {WORDS[Role(slot)]}"


class UseSuggested(Command[None]):
    """Change to the model a card suggested, as in Settings, unless you picked another since."""

    command = "models.use_suggested"
    only_yours = True
    decision_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        card = await session.get(Decision, self.decision_id)
        if card is None or card.kind not in (BETTER, ENDING) or card.about is None:
            raise NotAboutModelsError
        about = ModelBeside.model_validate(card.about)
        if _pick(about.yours) not in (await chosen_models(session)).get(about.slot, []):
            raise ModelChangedSinceError
        name = await replace_in(session, about.slot, _pick(about.other), _pick(about.yours), None)
        return Done(f"Use {name} {_for(about.slot)}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await suggest_better(session, await _example(session), "example", None)
        query = select(Decision.id).where(Decision.kind == BETTER).order_by(Decision.id.desc()).limit(1)
        return cls(decision_id=(await session.execute(query)).scalar_one())


class _ModelCard(DecisionKind):
    template = Template.CHOOSE

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        uses = isinstance(answer, ChooseAnswer) and answer.option == USE
        return UseSuggested(decision_id=card.id) if uses else None

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:
        about = (await session.execute(select(Decision.about).where(Decision.id == card.id))).scalar_one()
        return None if about is None else ModelBeside.model_validate(about)

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        about = await self.beside(session, card)
        if not isinstance(about, ModelBeside) or not isinstance(answer, ChooseAnswer):
            return None
        if answer.option == USE:
            of = f"your {about.slot} model" if about.slot in _SLOTS else f"the model for {WORDS[Role(about.slot)]}"
            return f"{about.other.name} is {of} now"
        if about.ends_on is not None:
            return f"Kept, until it ends on {day_words(about.ends_on)}."
        return "Kept. I won't suggest this one again, unless its price or score changes."


class BetterModel(_ModelCard):
    name = BETTER
    undated = "The model you have still answers, so nothing is lost while it waits"


class EndingModel(_ModelCard):
    name = ENDING


for _kind in (BetterModel(), EndingModel()):
    register_kind(_kind)


def _why(about: ModelBeside) -> str:
    if not about.better:
        return "It scores about the same as yours in public tests and costs less."
    cost = " and costs less" if about.costs_less else ", at about the same cost"
    return f"It scores higher than yours in public tests{cost}."


def _payload(about: ModelBeside, line: str) -> ChoosePayload:
    yours, other = _said(about.yours.name), _said(about.other.name)
    options = [Option(key=USE, label=f"Use {other}"), Option(key=KEEP, label=f"Keep {yours}")]
    return ChoosePayload(title=f"Use {other} {_for(about.slot)}?", line=line, options=options)


async def suggest_better(session: AsyncSession, about: ModelBeside, month: str, until: datetime | None) -> bool:
    """The month's one card, open until the next look. Whether it was raised now: once a month, whatever came of it."""
    card = RaiseDecision(
        kind=BETTER,
        matter_key=BETTER,
        material=month,
        payload=_payload(about, _why(about)),
        about=about.model_dump(mode="json"),
        expires_at=until,
    )
    return (await execute(session, card, actor=Actor.JESS)).change_set_id is not None


async def suggest_instead(session: AsyncSession, about: ModelBeside, zone: tzinfo) -> None:
    """Once for each end date the list gives your model."""
    if (ends_on := about.ends_on) is None:
        return
    evening = datetime.combine(ends_on - timedelta(days=1), _DECIDE_BY, zone).astimezone(UTC)
    card = RaiseDecision(
        kind=ENDING,
        matter_key=f"{ENDING}:{about.slot}",
        material=f"{ends_on}:{about.yours.model}"[:200],
        payload=_payload(about, f"The one you use ends on {day_words(ends_on)}. After that, it no longer answers."),
        about=about.model_dump(mode="json"),
        decide_by=max(evening, await database_now(session)),
    )
    await execute(session, card, actor=Actor.JESS)


async def declined(session: AsyncSession) -> dict[Pick, ModelSide]:
    """The models you said no to, each as it was when you last did."""
    query = select(Decision.about, Decision.answer).where(
        Decision.kind == BETTER,
        Decision.about.is_not(None),
        Decision.state.in_([DecisionState.ANSWERED.value, DecisionState.DISMISSED.value]),
    )
    found = {}
    for about, answer in await session.execute(query.order_by(Decision.created_at, Decision.id)):
        if answer is None or answer.get("option") == KEEP:
            other = ModelBeside.model_validate(about).other
            found[_pick(other)] = other
    return found


async def _ends(session: AsyncSession) -> dict[Pick, date | None]:
    """When each model of the lists ends, if it does."""
    rest = (select(literal(Place.OPENROUTER.value), it.model, it.ends_on) for it in (SpeechModel, EmbeddingModel))
    rows = await session.execute(union_all(select(ModelPrice.place, ModelPrice.model, ModelPrice.ends_on), *rest))
    return {Pick(place=Place(place), model=model): ends_on for place, model, ends_on in rows.all()}


def _is_over(kind: str, about: ModelBeside, picked: Sequence[Pick], ends: Mapping[Pick, date | None]) -> bool:
    """You no longer use the model, its end came or was taken back, or the other one can't take its place any more."""
    yours, other = _pick(about.yours), _pick(about.other)
    if yours not in picked or other in picked or other not in ends or ends[other] is not None:
        return True
    # One that left the list is still to replace
    return yours in ends and (ends[yours] is None) == (kind == ENDING)


async def _close_over(session: AsyncSession) -> None:
    query = select(Decision).where(Decision.kind.in_([BETTER, ENDING]), Decision.state == DecisionState.OPEN.value)
    cards = list((await session.execute(query.order_by(Decision.id).with_for_update())).scalars())
    if not cards:
        return
    picked, ends = await chosen_models(session), await _ends(session)
    for card in cards:
        about = ModelBeside.model_validate(card.about)
        if not _is_over(card.kind, about, picked.get(about.slot, []), ends):
            continue
        # Never a no: it is no longer a question
        await close(session, card, DecisionState.EXPIRED, None)
        if card.kind == ENDING:
            # Asked again if it ends after all, or you go back to it
            await session.execute(update(Decision).where(Decision.id == card.id).values(material=""))


class CloseSuggestions(Command[None]):
    """Close the cards that suggest a model and are no longer a question."""

    command = "models.close_suggestions"

    async def apply(self, session: AsyncSession) -> Done[None]:
        await _close_over(session)
        return Done("Closed the suggestions of models that no longer hold", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        # Its model has no end in the list
        about = await _example(session, date(2027, 1, 31))
        await suggest_instead(session, about, UTC)
        return cls()


async def _example(session: AsyncSession, ends_on: date | None = None) -> ModelBeside:
    main, other = await examples(session)
    await execute(session, PickModels(main=main), actor=Actor.YOU)
    yours, its = (ModelSide(place=each.place, model=each.model, name=each.model) for each in (main, other))
    return ModelBeside(slot="main", yours=yours, other=its, better=False, costs_less=True, ends_on=ends_on)


follow_tables({"model_choices"}, _close_over)
