"""What two texts share, whatever their case, accents and punctuation: how titles and names are told to be the same."""

import re
import unicodedata


def plain_words(text: str) -> list[str]:
    spread = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"\w+", "".join(each for each in spread if not unicodedata.combining(each)))


def key_of(text: str) -> str:
    """The same for two texts that differ by case, accents, spaces or punctuation alone."""
    return " ".join(plain_words(text))
