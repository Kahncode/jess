"""The card that proposes how to measure a goal (D204). Code writes its words, and keeps what each answer sets."""

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any, Self
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.watch_state import how_often, plain_line
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, OptionKey, Template
from jess.commands.decisions.views import DecisionNotFoundError, DecisionView, get_decision
from jess.commands.goals.common import PROPOSES, Method, plain_number, proposal_matter
from jess.commands.goals.measuring import DAILY, NewMeasure, SetMeasure
from jess.commands.items.common import Preset, ReviewRhythm, get_item
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, Done, execute
from jess.db.item_models import Item

_BY_WORK = "work"
_TITLE, _LABEL = 80, 200
_WHY = "Every goal needs a number, so I can tell you when it falls behind."
_ASKS = {
    ReviewRhythm.WEEKLY: "I ask you each week",
    ReviewRhythm.MONTHLY: "I ask you each month",
    ReviewRhythm.QUARTERLY: "I ask you every three months",
    ReviewRhythm.YEARLY: "I ask you each year",
}


class _Proposed(BaseModel):
    """What the card keeps: each way by its option."""

    ways: dict[str, NewMeasure]
    outside: bool


class ChooseMeasure(Command[None]):
    """Your answer: the goal is measured the way you chose, as the card kept it."""

    command = "measures.choose"
    decision_id: UUID
    option: OptionKey

    async def apply(self, session: AsyncSession) -> Done[None]:
        card = await get_decision(session, self.decision_id)
        if card.kind != PROPOSES or card.item_id is None:
            raise DecisionNotFoundError
        kept = _Proposed.model_validate(card.about)
        if (way := kept.ways.get(self.option)) is None:
            raise DecisionNotFoundError
        return await SetMeasure(item_id=card.item_id, tainted=kept.outside, **way.model_dump()).apply(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        goal = await example_item(session, "Read more", preset=Preset.GOAL)
        way = NewMeasure(name="Books read", target=Decimal(12), method=Method.DERIVED)
        item = await get_item(session, goal.id)
        raised = await execute(session, proposal_card(item, [way], {}, outside=False), actor=Actor.JESS)
        assert raised.value is not None  # noqa: S101 - just raised
        return cls(decision_id=raised.value.id, option="way-1")


class MeasureProposed(DecisionKind):
    name = PROPOSES
    template = Template.CHOOSE
    undated = "The goal is measured by the work done until then"
    words = CardWords.ITEMS

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not isinstance(answer, ChooseAnswer) or answer.option == _BY_WORK:
            return None
        return ChooseMeasure(decision_id=card.id, option=answer.option)

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        by_work = isinstance(answer, ChooseAnswer) and answer.option == _BY_WORK
        return "It is measured by the work done" if by_work else None


register_kind(MeasureProposed())


def _cut(text: str, most: int) -> str:
    return text if len(text) <= most else f"{text[: most - 1]}…"


def _known_by(way: NewMeasure, services: Mapping[UUID, str]) -> str:
    if way.method is Method.DERIVED:
        return "I count the tasks you finish"
    if way.asked_every is not None:
        return _ASKS[way.asked_every]
    where = urlsplit(way.page).netloc if way.page is not None else services.get(way.tool_id or UUID(int=0), "")
    return f"I read it from {where} {how_often(way.every_min or DAILY)}"


def _label(way: NewMeasure, services: Mapping[UUID, str]) -> str:
    """As "Longest run, from 5 to 21 km. I ask you each week"."""
    start = f"from {plain_number(way.start)} " if way.start is not None else ""
    unit = f" {way.unit}" if way.unit else ""
    known = _known_by(way, services)
    said = plain_line(f", {start}to {plain_number(way.target)}{unit}. {known}")
    return f"{_cut(plain_line(way.name), _LABEL - len(said))}{said}"


def proposal_card(
    item: Item, ways: Sequence[NewMeasure], services: Mapping[UUID, str], *, outside: bool
) -> RaiseDecision:
    keyed = {f"way-{at}": way for at, way in enumerate(ways, start=1)}
    options = [
        Option(key=key, label=_label(way, services), suggested=at == 0) for at, (key, way) in enumerate(keyed.items())
    ]
    options.append(Option(key=_BY_WORK, label="The work done on it, by the time its tasks take"))
    title = f"How do I know “{_cut(plain_line(item.title), _TITLE)}” is going well?"
    return RaiseDecision(
        kind=PROPOSES,
        matter_key=proposal_matter(item.id),
        payload=ChoosePayload(title=title, line=_WHY, options=options),
        item_id=item.id,
        about=_Proposed(ways=keyed, outside=outside).model_dump(mode="json"),
    )
