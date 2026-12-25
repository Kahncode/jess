"""
Keys pasted where a model would read them (features §18b, D96).

`find_keys` finds the known formats: they are removed without appeal, before the text is stored or read. `looks_random`
finds what may be a key, or an id or a hash: you are asked first.
"""

import math
import re
from collections import Counter
from collections.abc import Iterable
from itertools import pairwise
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from jess.commands.layer import CommandError

REMOVED = "[key removed]"
# The kinds of keys, as the app names them, and what each looks like. The most precise first
_FORMATS = {
    "Private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)",
    "OpenRouter": r"sk-or-(?:v\d+-)?[A-Za-z0-9_-]{8,}",
    "Anthropic": r"sk-ant-[A-Za-z0-9_-]{16,}",
    "Stripe": r"(?:sk|rk|whsec)_(?:live_|test_)?[A-Za-z0-9]{16,}",
    "OpenAI": r"sk-[A-Za-z0-9_-]{20,}",
    "AWS": r"(?:AKIA|ASIA)[A-Z0-9]{16}",
    "Google": r"AIza[A-Za-z0-9_-]{35}|GOCSPX-[A-Za-z0-9_-]{20,}|ya29\.[A-Za-z0-9_-]{20,}|1//0[A-Za-z0-9_-]{30,}",
    "GitHub": r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}",
    "GitLab": r"glpat-[A-Za-z0-9_-]{20,}",
    "Slack": r"xox[a-z]-[A-Za-z0-9-]{10,}|xapp-[A-Za-z0-9-]{10,}",
    "Notion": r"(?:ntn|secret)_[A-Za-z0-9]{30,}",
    "Linear": r"lin_(?:api|oauth)_[A-Za-z0-9]{20,}",
    "Hugging Face": r"hf_[A-Za-z0-9]{30,}",
    "npm": r"npm_[A-Za-z0-9]{36}",
    "SendGrid": r"SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}",
    "Tailscale": r"tskey-[a-z]+-[A-Za-z0-9-]{16,}",
    "Telegram": r"\d{8,10}:AA[A-Za-z0-9_-]{32,}",
    "age": r"AGE-SECRET-KEY-1[A-Z0-9]{40,}",
    "Sign-in token": r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",
}
# Not in the middle of a word: `task-or-…` holds no key
_KEYS = re.compile("|".join(f"(?P<f{n}>(?<![A-Za-z0-9])(?:{each}))" for n, each in enumerate(_FORMATS.values())))
_NAMES = tuple(_FORMATS)
_WORD = re.compile(r"[A-Za-z0-9_+=-]{16,}")
# Bits a character: words and names repeat their letters more
_RANDOM_BITS, _LONG, _FEWEST_DIGITS = 3.3, 32, 3


class FoundKey(BaseModel):
    """Where in the text as it was sent, so the app, which still has it, can offer to save it in the vault."""

    # What it opens: "OpenRouter"
    name: str
    start: int
    end: int


class MightBeKeyError(CommandError):
    """Nothing was stored or sent: the same text goes with `send_anyway`."""

    code = "might_be_a_key"

    def __init__(self, places: list[tuple[int, int]]) -> None:
        super().__init__("This looks random. I have not sent it yet")
        self.places = places

    def details(self) -> dict[str, Any]:
        return {"places": [{"start": start, "end": end} for start, end in self.places]}


class KeyInAnswerError(CommandError):
    status = 422
    code = "key_in_answer"

    def __init__(self) -> None:
        super().__init__("That looks like a key. Keys go in their own field, never in an answer")


def find_keys(text: str) -> list[FoundKey]:
    return [
        FoundKey(name=_NAMES[int((found.lastgroup or "f0")[1:])], start=found.start(), end=found.end())
        for found in _KEYS.finditer(text)
    ]


def without_keys(text: str, found: Iterable[FoundKey]) -> str:
    for key in sorted(found, key=lambda each: each.start, reverse=True):
        text = text[: key.start] + REMOVED + text[key.end :]
    return text


def looks_random(text: str) -> list[tuple[int, int]]:
    """Where a string looks like a key of no known format."""
    return [found.span() for found in _WORD.finditer(text) if _random(found.group())]


def _random(word: str) -> bool:
    if _is_uuid(word) or sum(each.isdigit() for each in word) < _FEWEST_DIGITS:
        return False
    counts = Counter(word).values()
    bits = -sum(count / len(word) * math.log2(count / len(word)) for count in counts)
    letters = [each for each in word if each.isalpha()]
    mixed = any(each.islower() for each in letters) and any(each.isupper() for each in letters)
    # `invoice-2026-12-24-final` is words: a key's letters and digits alternate
    turns = sum(a.isdigit() != b.isdigit() and a.isalnum() and b.isalnum() for a, b in pairwise(word))
    return bits >= _RANDOM_BITS and turns >= _FEWEST_DIGITS and (mixed or len(word) >= _LONG)


def _is_uuid(word: str) -> bool:
    try:
        UUID(word)
    except ValueError:
        return False
    return "-" in word
