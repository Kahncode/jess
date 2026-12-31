"""What a part came to, dealt in cards (tech §4.8): one, or as many as it takes, so that nothing found is dropped."""

from collections.abc import Callable, Sequence
from uuid import UUID

from jess.commands.importing.becoming import (
    MOST_QUESTIONS,
    MOST_THINGS,
    ChangeThings,
    NewCard,
    NewQuestion,
    NewThing,
    Outcome,
)


def dealt(things: Sequence[NewThing], questions: Sequence[NewQuestion]) -> list[NewCard]:
    """The things of a piece stay on one card when it holds them. A question goes with what its answers change."""
    cards = [_card(things, questions, at, first=not number) for number, at in enumerate(_places(things))]
    return cards or [NewCard(things=(), questions=())]


def _places(things: Sequence[NewThing]) -> list[list[int]]:
    """The positions of those on each card, what was made of a piece before what is left out."""
    of_piece: dict[UUID, list[int]] = {}
    for at, thing in enumerate(things):
        of_piece.setdefault(thing.piece_ids[0], []).append(at)
    found: list[list[int]] = []
    for places in of_piece.values():
        if not found or len(found[-1]) + len(places) > MOST_THINGS:
            found.append([])
        for place in places:
            if len(found[-1]) == MOST_THINGS:
                found.append([])
            found[-1].append(place)
    return [sorted(some, key=lambda at: (things[at].outcome == Outcome.LEFT_OUT, at)) for some in found]


def _card(things: Sequence[NewThing], questions: Sequence[NewQuestion], at: list[int], *, first: bool) -> NewCard:
    place_of = {place: number for number, place in enumerate(at)}
    asked = [each for each in questions if _is_about(each, place_of) or (first and not _about(each))]
    here = [moved(each, place_of.get) for each in asked[:MOST_QUESTIONS]]
    return NewCard(things=tuple(things[place] for place in at), questions=tuple(here))


def _about(question: NewQuestion) -> set[int]:
    return {thing for option in question.options for change in option.changes for thing in change.things}


def _is_about(question: NewQuestion, place_of: dict[int, int]) -> bool:
    return not place_of.keys().isdisjoint(_about(question))


def moved(question: NewQuestion, place_of: Callable[[int], int | None]) -> NewQuestion:
    """The same, about the things in their new places. One that has none isn't changed by an answer any more."""
    options = tuple(
        option.model_copy(update={"changes": tuple(_moved(option.changes, place_of))}) for option in question.options
    )
    return question.model_copy(update={"options": options})


def _moved(changes: Sequence[ChangeThings], place_of: Callable[[int], int | None]) -> list[ChangeThings]:
    places = [(each, tuple(at for thing in each.things if (at := place_of(thing)) is not None)) for each in changes]
    return [each.model_copy(update={"things": things}) for each, things in places if things]
