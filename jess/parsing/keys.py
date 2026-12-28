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
_KEYS = re.compile(rf"(?<![A-Za-z0-9])(?:{'|'.join(f'(?P<f{n}>{each})' for n, each in enumerate(_FORMATS.values()))})")
_NAMES = tuple(_FORMATS)
_WORD = re.compile(r"[A-Za-z0-9_+=-]{16,}")
# Bits a character: words and names repeat their letters more
_RANDOM_BITS, _LONG, _FEWEST_DIGITS = 3.3, 32, 3


# What a value is named by when it is a secret, right before its `:` or `=`: "DB_PASSWORD=…", "client_secret": "…"
_NAMES_ONE = (
    r"(?:pass(?:word|wd|phrase|code)s?|(?<!by)(?<!com)(?<!tres)(?<!sur)pass|pwd|mot de passe|passwort|secrets?|tokens?"
    r"|credentials?|(?:api|access|private|secret|auth|encryption|signing)[ _-]?keys?)"
)
# One of these is in each of them: a text without any, as most are, needs no slower look
_IN_NAMES = ("pass", "pwd", "secret", "token", "credential", "key")
# A program that reads it from elsewhere, and nothing more: a second argument may be the secret itself
_LOOKED_UP = (
    r"(?:[a-z_]\w*\.)*(?:environ|getenv|env|config|settings|secrets|getpass|get_secret)(?:\.get)?"
    r"""(?:\((?:"[a-z_][\w.-]*"|'[a-z_][\w.-]*')?\)|\[(?:"[a-z_][\w.-]*"|'[a-z_][\w.-]*')\])[ \t]*(?=[,;)\]}#\r\n]|\Z)"""
)
_AFTER_NAME = rf"""["']?[ \t]*(?>=>|:=|=|:)(?>[ \t]*)(?!{_LOOKED_UP})"""
_NAMED = re.compile(
    rf"""(?P<name>{_NAMES_ONE}){_AFTER_NAME}"""
    r"""(?:"(?P<double>(?:[^"\\\n]|\\.){4,})"(?=[\s,;:)\]}>&|"'`]|\Z)"""
    r"""|'(?P<single>(?:[^'\\\n]|\\.){4,})'(?=[\s,;:)\]}>&|"'`]|\Z)"""
    # What a program calls, with the rest of the line: the secret may be in it
    r"""|(?P<call>[a-z_][\w.]*[(\[][^\n]{0,500})|(?P<bare>["'](?!["'])\S{4,}|[^\s"',;]\S{3,}))""",
    re.IGNORECASE,
)
# A line of settings, whose value is all that follows: "DB_PASSWORD=…", "export TOKEN=…", "# old_password = …"
_SETTING = re.compile(
    rf"""^[^=\n({{\[,;?&]*?(?P<name>{_NAMES_ONE})["']?[ \t]*(?::=|=(?![=>]))(?>[ \t]*)"""
    rf"""(?!{_LOOKED_UP})(?P<value>\S[^\n]*)""",
    re.IGNORECASE | re.MULTILINE,
)
# In notes, on a command's line and in XML: "**Password:** `…`", "Password:" above it, "the password is …",
# "--password …", "<password>…</password>". With nothing plainer to go by, only what has a letter and a digit
_IN_WORDS = re.compile(
    rf"""(?P<name>{_NAMES_ONE})(?:["'`*_]*+(?:"""
    r"""[ \t]*+[:=][ \t"'`*_]*+(?:(?<!=)\r?\n[ \t>*`-]*+(?![\w. -]+[:=]))?"""
    r"""|[ \t]++(?:(?:is|est|ist)[ \t]++)?["'`*_]*+(?!https?:))|>\s*+)"""
    rf"""(?!{_LOOKED_UP})(?=[^\s"'`<|]{{0,200}}\d)(?=[^\s"'`<|]{{0,200}}[a-z])"""
    r"""(?P<value>[^\s"'`<|]{6,})(?<![.,;:)\]}*_])""",
    re.IGNORECASE,
)
_QUOTED = re.compile(r"""(["'])(?P<inside>(?:(?!\1)[^\\]|\\.)*)\1[ \t,;)\]}]*(?:(?:#|//)[^\n]*)?""")
_IN_ADDRESS = re.compile(r"://[^\s/:@]{0,200}:(?P<value>[^\s/@]{1,500})@")
_BEARER = re.compile(r"\b(?:Bearer|Basic)[ \t]+(?=[A-Za-z._~+/=-]*\d)(?P<value>[A-Za-z0-9._~+/=-]{16,})")
# "password (2)": the second column with that name
_IS_SECRET_NAME = re.compile(rf"{_NAMES_ONE}[\s:*]*(?:\(\d+\)\s*)?$", re.IGNORECASE)
# An id in some tools, a secret in others
_MAY_BE_SECRET_NAME = re.compile(r"\s*keys?[\s:*]*(?:\(\d+\)\s*)?", re.IGNORECASE)
# How many, as a model's: "max_tokens=4096"
_COUNTED = re.compile(r"tokens[\s:*]*(?:\(\d+\)\s*)?$", re.IGNORECASE)
# Where the secret is, or that there is none, rather than the secret itself
_NO_VALUE = re.compile(
    r"\$\{[\w. ]*\}|\$?\{\{[\w. |-]*\}\}|\$\([^\n]*\)|\$[A-Z_][A-Z0-9_]*|<[^>]*>|%\w+%|\*+|\[[^\]]*\]"
    r"|null|none|true|false|undefined",
    re.IGNORECASE,
)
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


def may_be_secret_name(name: str) -> bool:
    """Of a field or a column, a bare "key": what it holds is a secret if it looks like one."""
    return _MAY_BE_SECRET_NAME.fullmatch(name) is not None


def is_secret_under(name: str, value: str) -> bool:
    """Whether a value is a secret by the name of the field or the column that holds it."""
    if may_be_secret_name(name):
        return bool(looks_random(value))
    return is_secret_name(name) and _is_secret_value(name, value)


def _is_secret_value(name: str, value: str) -> bool:
    """What is named so, unless it only says where the secret is, or how many there are."""
    said = value.strip()
    counted = said.isdecimal() and _COUNTED.search(name) is not None
    return bool(said) and not counted and _NO_VALUE.fullmatch(said) is None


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
    for pattern in (_IN_ADDRESS, _BEARER):
        for match in pattern.finditer(text):
            if _is_secret_value("", match["value"]):
                yield FoundKey(name="Password", start=match.start("value"), end=match.end("value"))
    folded = text.casefold()
    if any(each in folded for each in _IN_NAMES):
        yield from _named_as_secrets(text)


def _named_as_secrets(text: str) -> Iterator[FoundKey]:
    for match in _SETTING.finditer(text):
        value = match["value"].rstrip()
        start = match.start("value")
        if (quoted := _QUOTED.fullmatch(value)) is not None:
            value, start = quoted["inside"], start + quoted.start("inside")
        if _is_secret_value(match["name"], value.split(" #")[0].rstrip(" ,;")):
            yield FoundKey(name=_said(match["name"]), start=start, end=start + len(value))
    for match in _NAMED.finditer(text):
        group = next(each for each in ("double", "single", "call", "bare") if match[each] is not None)
        # What closes the words around it is not of it
        whole = match[group].rstrip(" \t\r,;\"')") if group == "bare" else match[group].rstrip()
        value = whole.rstrip(" \t\r,;\"')]}") if group == "bare" else whole
        if all(_is_secret_value(match["name"], each) for each in (whole, value)) and not (
            group == "bare" and _is_prose(text, match, value)
        ):
            start = match.start(group)
            yield FoundKey(name=_said(match["name"]), start=start, end=start + len(value))
    for match in _IN_WORDS.finditer(text):
        if _is_secret_value(match["name"], match["value"]):
            yield FoundKey(name=_said(match["name"]), start=match.start("value"), end=match.end("value"))


def _said(name: str) -> str:
    return " ".join(re.split(r"[ _-]+", name)).capitalize()


def _is_prose(text: str, match: re.Match[str], value: str) -> bool:
    """`password: change it every month`."""
    after = match.start("bare") + len(value)
    return value.isalpha() and value.islower() and _WORDS_AFTER.match(text, after) is not None
