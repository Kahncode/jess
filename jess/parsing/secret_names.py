"""What is a secret by the name of what holds it (tech §4.8): a setting, a field, a column, or the entry beside it."""

import re
from collections.abc import Iterable
from typing import Any

from jess.parsing.keys import looks_random

# What a value is named by when it is a secret, right before its `:` or `=`: "DB_PASSWORD=…", "client_secret": "…"
NAMES_ONE = (
    r"(?:pass(?:word|wd|phrase|code)s?|(?<!by)(?<!com)(?<!tres)(?<!sur)pass|pwd|mot de passe|passwort|secrets?|tokens?"
    r"|credentials?|(?:api|access|private|secret|auth|encryption|signing)[ _-]?keys?)"
)
# Where a word starts inside a name: "db_password", "db-password", "dbPassword"
_NEXT = r"(?:[_-]|(?-i:(?<=[a-z0-9])(?=[A-Z])))"
# What ends the name of something about a secret, and not of one: "PASSWORD_FILE", "token_type", "expiresAt"
_ABOUT_ONE = (
    r"(?:files?|path|dir|ur[li]|endpoint|ids?|name|type|at|in|on|date|expiry|expires|expiration|ttl|length|len|size|count"
    r"|limit|budget|min|max|used|usage|policy|enabled|required|version|algorithm|manager|rate|through)"
)
# What a name may still have after that word: "DB_PASSWORD_PROD", "SECRET_KEY_BASE", "password2", "dbPasswordProd"
MORE = (
    rf"(?![\w-]{{0,80}}?{_NEXT}{_ABOUT_ONE}(?![\w-]))"
    rf"(?:\d{{1,4}}(?!\d))?+(?:{_NEXT}[a-z0-9]{{1,40}}+){{0,8}}+(?:[ ]\d\d?(?!\w))?+"
)

# "password (2)": the second column with that name
_IS_SECRET_NAME = re.compile(rf"{NAMES_ONE}{MORE}[\s:*]*(?:\(\d+\)\s*)?$", re.IGNORECASE)
# An id in some tools, a secret in others
_MAY_BE_SECRET_NAME = re.compile(r"\s*keys?[\s:*]*(?:\(\d+\)\s*)?", re.IGNORECASE)
# How many, as a model's: "max_tokens=4096"
_COUNTED = re.compile(rf"tokens(?:{_NEXT}[a-z0-9]+)*[\s:*]*(?:\(\d+\)\s*)?$", re.IGNORECASE)
# Where the secret is, or that there is none, rather than the secret itself
_NO_VALUE = re.compile(
    r"\$\{[\w. ]*\}|\$?\{\{[\w. |-]*\}\}|\$\([^\n]*\)|\$[A-Z_][A-Z0-9_]*|<[^>]*>|%\w+%|\*+|\[[^\]]*\]"
    r"|null|none|true|false|undefined",
    re.IGNORECASE,
)
# One entry of a list of settings, as Kubernetes or Postman write them: {"name": "DB_PASSWORD", "value": "…"}
NAME_FIELD = r"(?:name|key|label|field|variable|var|env|title)"
VALUE_FIELD = r"(?:(?:[a-z]{1,20}[ _-]?)?values?|val)"
_NAME_FIELD = re.compile(rf"[\s*]*{NAME_FIELD}[\s*]*", re.IGNORECASE)
_VALUE_FIELD = re.compile(rf"[\s*]*{VALUE_FIELD}[\s*]*", re.IGNORECASE)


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
    return is_secret_name(name) and is_secret_value(name, value)


def is_secret_value(name: str, value: str) -> bool:
    """What is named so, unless it only says where the secret is, or how many there are."""
    said = value.strip()
    counted = said.isdecimal() and _COUNTED.search(name) is not None
    return bool(said) and not counted and _NO_VALUE.fullmatch(said) is None


def is_name_field(name: str) -> bool:
    return _NAME_FIELD.fullmatch(name) is not None


def is_value_field(name: str) -> bool:
    return _VALUE_FIELD.fullmatch(name) is not None


def named_beside(entry: Iterable[tuple[str, Any]]) -> str:
    """The name of the secret that the value in this entry is, or nothing."""
    names = (each for field, each in entry if is_name_field(field) and isinstance(each, str))
    return next((each for each in names if is_secret_name(each) or may_be_secret_name(each)), "")
