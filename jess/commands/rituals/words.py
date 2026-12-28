"""The words the parts share. Every date and time is a field of its row, for the app and the model to write."""

from collections.abc import Sequence

_NUMBERS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def number(count: int) -> str:
    return _NUMBERS[count] if count < len(_NUMBERS) else str(count)


def counted(count: int, words: tuple[str, str]) -> str:
    return f"{number(count)} {words[0] if count == 1 else words[1]}"


def sentence(parts: Sequence[str]) -> str:
    """As "Two done, three slipped."; empty when there is nothing to say."""
    said = ", ".join(parts)
    return f"{said[:1].upper()}{said[1:]}." if said else ""
