"""Finding a topic's place in a text, and cutting the text by its topics (tech §2.9)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from jess.commands.going_through.places import Place, find, pieces, sentences

TEXT = "Hello Alex.\nThe tiles are 40 € a box. Order them by Friday!\n\nThe van is “booked” for noon"


def units(text: str) -> list[str]:
    return [text[each.start : each.end] for each in sentences(text)]


@given(st.text(alphabet="ab .!?\n\u2019", max_size=60))
def test_the_sentences_are_all_of_the_text(text: str) -> None:
    assert "".join(units(text)) == text


@pytest.mark.parametrize(
    ("said", "excerpt", "place"),
    [
        ((1, 2), "Order them by Friday", (1, 2, "Order them by Friday", 2)),
        # In other sentences than those said: it is where the excerpt is
        ((0, 0), 'van is "booked"', (3, 3, "van is “booked”", 3)),
        # Over two sentences
        ((1, 2), "a box. Order them", (1, 2, "a box. Order them", 1)),
        ((1, 2), "Order them by Monday", None),
        # It would be found anywhere
        ((1, 1), "The", None),
    ],
)
def test_an_excerpt_says_where_its_topic_is(
    said: tuple[int, int], excerpt: str, place: tuple[int, int, str, int] | None
) -> None:
    assert find(units(TEXT), *said, excerpt) == (place and Place(*place))


def test_no_piece_holds_two_topics_but_a_sentence_about_both() -> None:
    places = [(0, Place(0, 2, "x", 0)), (1, Place(2, 3, "y", 2))]
    cut = [(each.first, each.last, set(each.topics)) for each in pieces(range(5), places)]
    assert cut == [(0, 1, {0}), (2, 2, {0, 1}), (3, 3, {1}), (4, 4, set())]
