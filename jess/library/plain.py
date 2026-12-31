"""
Whether a text shown to you holds code (features §17): you are never asked about code.

It finds what gives code away, not every line that could be some: a fence, a backtick, a definition, a call, a
comparison, a block's first line, a value given to a name, a file. A sentence starts with a capital, a line of code
rarely does: "If they ask twice:" is words, "if asked:" is code.
"""

import re
from collections.abc import Iterable, Iterator

_CODE = re.compile(
    r"`"
    r"|^\s*(?:async\s+)?def\s+\w+\s*\(|^\s*class\s+\w+\s*[:(]|^\s*@\w[\w.]*\s*$"
    r"|^\s*import\s+[\w.]+(?:\s+as\s+\w+)?\s*$|^\s*from\s+[\w.]+\s+import\s"
    # A call, and a name code would have: read_invoice(pdf), amounts.total, given.text
    r"|\b\w*_\w*\(|\b[a-z_]\w*\.[a-z_]\w*\("
    # Any other call, but not the end of a word: invoice(s), child(ren)
    r"|\b[^\W\d]\w*\((?!(?:e?s|ies|ren|e?n|e|r)\))"
    r"|\w\s*[=!]=\s*\S|[-+*/<>]=|[-=]>|[{;]\s*$|^\s*[}\])]+\s*$"
    r"|^\s*(?:if|elif|while|with|except)\b.*:\s*$|^\s*(?:else|try|finally|except)\s*:\s*$"
    r"|^\s*for\s+\w+(?:\s*,\s*\w+)*\s+in\s.*:\s*$|^\s*return(?:\s+[\w.]+)?\s*$"
    # total = amount * 2, but not "Total = €480"
    r"|^\s*[a-z_][\w.]*\s*=\s*[\w\"'\[({-]"
    r"|\b[\w/-]+\.(?:py|toml|json|css|md|js|ts)\b",
    re.MULTILINE,
)
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")


def has_code(text: str) -> bool:
    return _CODE.search(text) is not None


def in_plain_words(text: str) -> str:
    """For what a card says. `ValueError` when it holds code."""
    if has_code(text):
        msg = "plain words, for someone who reads no code: no code, no file and no function's name"
        raise ValueError(msg)
    return text


def without_code(lines: Iterable[str]) -> Iterator[str]:
    """The lines of a text that are words: none of a block of code, nor of a table, nor one that holds code."""
    fence: str | None = None
    for line in lines:
        if (mark := _FENCE.match(line)) is not None:
            fence = None if fence is not None and mark[1].startswith(fence) else fence or mark[1]
            continue
        if fence is None and not line.lstrip().startswith("|") and not has_code(line):
            yield line
