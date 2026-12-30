"""
How a key is told from the rest of a pasted configuration (tech §5.2), without a model.

A placeholder stands for the whole of a variable, and is swapped in a header or an address alone. So a variable that is a
key goes to the vault, and a key inside something longer, or in the command, can't be kept from the server: it is refused.
Where it isn't clear, it counts as a key.
"""

import re
from itertools import pairwise
from urllib.parse import urlsplit

_NAMED = (
    r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|PASSPHRASE|(?<![A-Z])PASS|(?<=[^A-Z])PWD|PAT|CREDENTIALS?|AUTH|AUTHORIZATION"
    r"|BEARER|COOKIE)([_-]?[0-9]+|[_-]ID)?"
)
_KEY_NAME = re.compile(rf"{_NAMED}$", re.IGNORECASE)
_KEY_VALUE = re.compile(
    r"((sk|pk|rk|xox[a-z]|glpat)[-_]|(gh[pousr]|github_pat|ntn|secret|hf)_|AKIA|ya29\.|eyJ)[-_A-Za-z0-9.]{12,}"
    r"|(?=[^0-9]*[0-9])(?=[^A-Za-z]*[A-Za-z])[A-Za-z0-9_-]{32,}"
)
_BEARER = re.compile(r"Bearer\s+\S+", re.IGNORECASE)
_NOT_OF_A_WORD = re.compile(r"[^A-Za-z0-9_.-]+")
# A parameter of an address, a header, or a field of JSON, whose name is a key's, with something in it
_NAMED_INSIDE = re.compile(rf"""{_NAMED}[\\"']*\s*[:=]\s*[\\"']*[^\s\\"'*&;,}}]""", re.IGNORECASE)
_PASSWORD_INSIDE = re.compile(r"://[^\s/?#@]*:[^\s/?#]+@")
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY")


def is_key(name: str, value: str) -> bool:
    """The whole of this variable is one, by its name or by its value."""
    whole = _KEY_VALUE.fullmatch(value) or _BEARER.fullmatch(value)
    return _KEY_NAME.search(name) is not None or whole is not None or _has_password(value)


def holds_key(text: str) -> bool:
    """It is one, or has one somewhere inside."""
    if any(each.search(text) for each in (_BEARER, _NAMED_INSIDE, _PASSWORD_INSIDE, _PRIVATE_KEY)):
        return True
    return any(_KEY_VALUE.fullmatch(word) for word in _NOT_OF_A_WORD.split(text))


def key_in_command(arguments: tuple[str, ...]) -> bool:
    """In what an option of a key's name is given, joined by = or in the next word, or in any other word."""
    for word, after in pairwise((*arguments, "")):
        option, joined, value = word.partition("=") if word.startswith("-") else ("", "", word)
        if _KEY_NAME.search(option.replace("-", "_")):
            if value if joined else after and not after.startswith("-"):
                return True
        elif holds_key(value):
            return True
    return False


def _has_password(value: str) -> bool:
    try:
        return "://" in value and urlsplit(value).password is not None
    except ValueError:
        return False
