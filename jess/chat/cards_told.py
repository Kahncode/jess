"""
The Inbox card a chat is about, as its turns read it: what it asks, what stands beside it, and what was answered so far.

Data to talk about: no tool answers a card, only your tap does (features §9a). Its words from outside are checked and
marked as a tool's answer is.
"""

import json
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from jess.chat.cards import is_outside, read_cards, with_named
from jess.commands.decisions.templates import (
    ApproveAnswer,
    ApprovePayload,
    ChooseAnswer,
    ChoosePayload,
    ConfirmAnswer,
    ConfirmPayload,
    FillInAnswer,
)
from jess.commands.decisions.views import DecisionState, DecisionView
from jess.jobs import Work
from jess.outside.gate import Gate
from jess.outside.markers import cut
from jess.outside.sources import Whose, declare
from jess.tools.loaded import loaded_in, record_sources

_BESIDE_LENGTH = 12_000
# The last ones
_MOST_ANSWERED = 10
# A text that seems to give orders was kept from the models: its own card doesn't let it in
_KEPT_OUT = frozenset({"injection", "injections"})


class CardTold(BaseModel):
    asks: str
    beside: str | None = None


class OutsideCardTold(CardTold):
    pass


declare(CardTold, Whose.YOURS)
declare(OutsideCardTold, Whose.OUTSIDE)


async def tell_cards(work: Work, gate: Gate, chat_id: UUID) -> tuple[str, str] | None:
    """The card in hand, then those answered. None: the chat is about no card. Before the turn's own transaction."""
    async with work.transaction() as session:
        cards = await read_cards(session, chat_id)
        in_hand = cards.pop() if cards and cards[-1].state is DecisionState.OPEN else None
        told = [*cards[-_MOST_ANSWERED:], *([in_hand] if in_hand else [])]
        named = [await with_named(session, card) for card in told]
        outside = {card.id for card in named if await is_outside(session, card)}
        for card in named:
            loaded = loaded_in(card)
            loaded.untrusted |= card.id in outside
            await record_sources(session, gate.held.id, loaded)
    if not told:
        return None
    said = [await _told(gate, card, outside=card.id in outside) for card in told]
    now = said.pop() if in_hand else "None: no other card waits in their Inbox"
    return now, "\n".join(said) or "None"


async def _told(gate: Gate, card: DecisionView, *, outside: bool) -> str:
    kind = OutsideCardTold if outside else CardTold
    shown = await gate.answer(kind(asks=_asks(card), beside=_beside(card)), ())
    about: dict[str, Any] = {"decision_id": str(card.id), **shown.content}
    if card.state is DecisionState.OPEN:
        about["state"] = "open: only the user answers it, with a tap"
    else:
        about["state"], about["answer"] = card.state.value, _answer(card)
    return json.dumps({name: each for name, each in about.items() if each is not None}, ensure_ascii=False)


def _asks(card: DecisionView) -> str:
    payload = card.payload
    match payload:
        case ChoosePayload():
            line = payload.line
            answers = [f"Option {number}: {each.label}" for number, each in enumerate(payload.options, 1)]
        case ConfirmPayload():
            line, answers = payload.line, [f"Yes: {payload.yes_label}", f"No: {payload.no_label}"]
        case ApprovePayload():
            facts = [f"{each.label}: {each.value}{f' ({each.note})' if each.note else ''}" for each in payload.facts]
            warnings = [payload.large_warning.model_dump_json()] if payload.large_warning else []
            line = "\n".join([*facts, *warnings, *filter(None, (payload.warning, payload.quoted))])
            answers = [f"Yes: {payload.yes_label}", f"No: {payload.no_label}"]
        case _:
            line, answers = payload.line, [f"To fill in: {payload.field.label}"]
    return "\n".join([payload.title, *([line] if line else []), *answers])


def _beside(card: DecisionView) -> str | None:
    if card.beside is None:
        return None
    if card.beside.kind in _KEPT_OUT:
        return "The text itself is kept from you"
    return cut(card.beside.model_dump_json(exclude_none=True), _BESIDE_LENGTH)


def _answer(card: DecisionView) -> str | None:
    """By its place on the card, or as you typed it: never words of the card."""
    payload, answer = card.payload, card.answer
    match answer:
        case ChooseAnswer() if isinstance(payload, ChoosePayload):
            keys = [each.key for each in payload.options]
            return f"Option {keys.index(answer.option) + 1}" if answer.option in keys else None
        case ConfirmAnswer():
            return "Yes" if answer.confirmed else "No"
        case ApproveAnswer():
            return ("Yes" if answer.approved else "No") + (f": {answer.reason}" if answer.reason else "")
        case FillInAnswer():
            return answer.value
        case _:
            return None
