"""
Keys written where a model would read them (features §18b, D96).

`find_keys` finds the known formats: they are removed without appeal, before the text is stored or read. `looks_random`
finds what may be a key, or an id or a hash: you are asked first. `find_secrets` finds the known formats and what is
named as a secret, as in a file of settings: for a dump, which nobody goes through with you (tech §4.8).

Here, not in the commands, so that the process that reads files takes them out itself.
"""

import math
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from itertools import pairwise
from uuid import UUID

from pydantic import BaseModel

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


# What a value is named by when it is a secret, right before its `:` or `=`: "DB_PASSWORD=…", "client_secret": "…"
_NAMES_ONE = (
    r"(?:pass(?:word|wd|phrase|code)|pwd|mot de passe|passwort|secret|token|credentials?"
    r"|(?:api|access|private|secret|auth|encryption|signing)[ _-]?key)"
)
_NAMED = re.compile(
    rf"""(?P<name>{_NAMES_ONE})["']?[ \t]*(?:=>|:=|=|:)[ \t]*"""
    r"""(?:"(?P<double>(?:[^"\\\n]|\\.){4,})"|'(?P<single>(?:[^'\\\n]|\\.){4,})'|(?P<bare>[^\s"',;]{4,}))""",
    re.IGNORECASE,
)
_IN_ADDRESS = re.compile(r"://[^\s/:@]{0,200}:(?P<value>[^\s/@]{1,500})@")
_BEARER = re.compile(r"\b(?:Bearer|Basic)[ \t]+(?=[A-Za-z._~+/=-]*\d)(?P<value>[A-Za-z0-9._~+/=-]{16,})")
_IS_SECRET_NAME = re.compile(rf"{_NAMES_ONE}\s*$", re.IGNORECASE)
# Where the secret is, or that there is none, rather than the secret itself
_NO_VALUE = re.compile(
    r"\$\{.*|\$\(.*|\$[A-Z_][A-Z0-9_]*|\{\{.*|<[^>]*>|%\w+%|\*+|\[[^\]]*\]|null|none|true|false|undefined",
    re.IGNORECASE,
)
_CODE = re.compile(r"[\w.]+[\[(].*")
_WORDS_AFTER = re.compile(r"[,.]?[ \t]+\w")


class FoundKey(BaseModel):
    """Where in the text as it was sent, so the app, which still has it, can offer to save it in the vault."""

    # What it opens: "OpenRouter"
    name: str
    start: int
    end: int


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


def is_secret_name(name: str) -> bool:
    """Of a field or a column: what it holds is a secret, whatever it looks like."""
    return _IS_SECRET_NAME.search(name) is not None


def is_secret_value(value: str) -> bool:
    """What a field with such a name holds, unless it only says where the secret is."""
    return bool(value.strip()) and value != REMOVED and _NO_VALUE.fullmatch(value.strip()) is None


def find_secrets(text: str) -> list[FoundKey]:
    """The known formats, and what is written as a secret: named so, in an address, or in a request's header."""
    found: list[FoundKey] = []
    # The known formats first: of two at one place, theirs is the name
    for each in sorted([*find_keys(text), *_written_as_secrets(text)], key=lambda key: key.start):
        if found and each.start < found[-1].end:
            found[-1] = found[-1].model_copy(update={"end": max(each.end, found[-1].end)})
        else:
            found.append(each)
    return found


def _written_as_secrets(text: str) -> Iterator[FoundKey]:
    for match in _NAMED.finditer(text):
        group = match.lastgroup or "bare"
        value = match.group(group)
        if is_secret_value(value) and not (group == "bare" and _is_prose(text, value, match.end())):
            name = " ".join(re.split(r"[ _-]+", match["name"])).capitalize()
            yield FoundKey(name=name, start=match.start(group), end=match.end(group))
    for pattern in (_IN_ADDRESS, _BEARER):
        for match in pattern.finditer(text):
            if is_secret_value(match["value"]):
                yield FoundKey(name="Password", start=match.start("value"), end=match.end("value"))


def _is_prose(text: str, value: str, end: int) -> bool:
    """`password: change it every month`, or a line of a program."""
    return _CODE.fullmatch(value) is not None or (
        value.isalpha() and value.islower() and _WORDS_AFTER.match(text, end) is not None
    )
