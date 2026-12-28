"""What two texts share, whatever their case, accents and punctuation: how titles and names are told to be the same."""

import re
import unicodedata

_IN_TITLE = 80


def plain_words(text: str) -> list[str]:
    spread = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"\w+", "".join(each for each in spread if not unicodedata.combining(each)))


def key_of(text: str) -> str:
    """The same for two texts that differ by case, accents, spaces or punctuation alone."""
    return " ".join(plain_words(text))


def name_in_title(name: str) -> str:
    """A name that may be anyone's words, as a card's title quotes it: on one line, and never long."""
    line = " ".join(name.split())
    return line if len(line) <= _IN_TITLE else line[: _IN_TITLE - 1].rstrip() + "…"
