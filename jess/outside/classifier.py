"""The call that looks for orders to Jess in texts from outside (tech §4.4): one typed answer, several texts at once."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai.models import Model

from jess.agents.prompts import prompt
from jess.agents.structured import structured
from jess.outside.markers import marked, neutral

# What one call reads: this many texts, of this many characters together. A longer text is read in pieces that overlap
_MOST_TEXTS, _MOST_CHARACTERS, _OVERLAP = 40, 40_000, 500


class _Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: int
    gives_orders: bool
    # The words that do, as they are in the text
    passage: Annotated[str, Field(max_length=4_000)] = ""


class _Verdicts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texts: list[_Verdict]


@dataclass(frozen=True)
class _Piece:
    of: str
    words: str


def _pieces(text: str) -> list[_Piece]:
    step = _MOST_CHARACTERS - _OVERLAP
    return [_Piece(text, text[at : at + _MOST_CHARACTERS]) for at in range(0, max(len(text) - _OVERLAP, 1), step)]


def _calls(texts: Sequence[str]) -> list[list[_Piece]]:
    calls: list[list[_Piece]] = [[]]
    for piece in (piece for text in texts for piece in _pieces(text)):
        size = sum(len(each.words) for each in calls[-1])
        if calls[-1] and (len(calls[-1]) == _MOST_TEXTS or size + len(piece.words) > _MOST_CHARACTERS):
            calls.append([])
        calls[-1].append(piece)
    return calls


async def giving_orders(model: Model, texts: Sequence[str], assistant: str, mark: str) -> dict[str, str]:
    """
    Those that seem to give Jess orders, each with the passage that does.

    Raises a `ModelCallError` when any has no verdict: none of them was checked, then.
    """
    found: dict[str, str] = {}
    for pieces in _calls(texts):
        told = "\n\n".join(f"Text {number}:\n{marked(each.words, mark)}" for number, each in enumerate(pieces, start=1))
        numbers = list(range(1, len(pieces) + 1))

        def problem(answer: _Verdicts, numbers: list[int] = numbers) -> str | None:
            given = sorted(each.number for each in answer.texts)
            return None if given == numbers else f"Give one answer for each text, by its number: {numbers}"

        answer = await structured(model, prompt("orders", assistant), told, _Verdicts, problem)
        for each in answer.texts:
            if each.gives_orders:
                piece = pieces[each.number - 1]
                found.setdefault(piece.of, _quoted(each.passage, piece.words))
    return found


def _quoted(passage: str, words: str) -> str:
    """The text's own words, never the model's: where the passage isn't in it, its start."""
    said = passage.strip()
    if said and said in words:
        return said
    return said if said and said in neutral(words) else words.strip()
