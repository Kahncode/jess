"""
How data is built, without a word of it (D171): what the run that mends a script is told of what broke it.

A name is said only when the script's own code has it, as someone else may have chosen any other. Of a text, only its
form: whether it is empty, its length, and for a short one where its digits, letters and signs are.
"""

import ast
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from jess.library.graph import parsed
from jess.library.needing import stands_on
from jess.library.tree import Tree, script_path

_MOST_PARTS, _MOST_FORMS = 150, 6
_SHORT = 24
_SIGNS = frozenset(".,:;/-+()%'\"_@#$€£*=")
_OTHER = "(another name)"
_TAGS = "</"


@dataclass(frozen=True)
class Part:
    """One place in the data, and what is there: "given.invoices[].due", "missing 1 time; a text like 99/99/9999 4 times"."""

    at: str
    holds: str


def names_in(content: bytes) -> Iterator[str]:
    """The names and texts written out in its code: those that may be said of its data."""
    code = parsed(content)
    for each in ast.walk(code) if code is not None else ():
        match each:
            case ast.Name(id=name) | ast.Attribute(attr=name) | ast.keyword(arg=str(name)) | ast.arg(arg=name):
                yield name
            case ast.Constant(value=str(name)):
                yield name


def names_of(script: str, tree: Tree) -> frozenset[str]:
    """Those of the script, with the shared modules it stands on."""
    return frozenset(name for path in stands_on(script_path(script), tree) for name in names_in(tree[path]))


def shape_of(data: dict[str, object], known: frozenset[str]) -> tuple[Part, ...]:
    """The names at its top are code's own. `known`: the others that may be said."""
    found: dict[str, Counter[str]] = defaultdict(Counter)
    for name, value in data.items():
        for at, form in _walk(name, value, known):
            found[at][form] += 1
    parts = [Part(at, _together(forms)) for at, forms in found.items()]
    left = len(parts) - _MOST_PARTS
    return tuple(parts[:_MOST_PARTS]) + ((Part("more", f"{left} other places"),) if left > 0 else ())


def _together(forms: Counter[str]) -> str:
    """The rarest first: what breaks a script is seldom what is there most."""
    said = [f"{form} ({count})" for form, count in sorted(forms.items(), key=lambda each: (each[1], each[0]))]
    left = len(said) - _MOST_FORMS
    return "; ".join([*said[:_MOST_FORMS], *([f"{left} other forms"] if left > 0 else [])])


def _walk(at: str, value: object, known: frozenset[str]) -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        yield at, "an object" if value else "an empty object"
        for name, each in value.items():
            yield from _walk(_under(at, name, known), each, known)
    elif isinstance(value, list):
        yield at, f"a list of {len(value)}"
        inside = f"{at}[]"
        for each in value:
            yield from _walk(inside, each, known)
        objects = [each for each in value if isinstance(each, dict)]
        for name in dict.fromkeys(name for each in objects for name in each):
            yield from ((_under(inside, name, known), "missing") for each in objects if name not in each)
    else:
        yield at, _form(value)


def _under(at: str, name: str, known: frozenset[str]) -> str:
    return f"{at}.{name if name in known else _OTHER}"


def _form(value: object) -> str:
    if isinstance(value, str):
        return _text(value)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true or false"
    kind = "a whole number" if isinstance(value, int) else "a number"
    return f"{kind}, {'0' if not value else 'negative' if value < 0 else 'positive'}"  # pyright: ignore[reportOperatorIssue] - JSON has no other


def _text(text: str) -> str:
    if not text.strip():
        return "a text of spaces" if text else "an empty text"
    more = [
        said
        for said, there in (
            ("several lines", "\n" in text),
            ("letters beyond ASCII", not text.isascii()),
            ("characters that couldn't be decoded", "\ufffd" in text),
            ("tags", _TAGS in text),
        )
        if there
    ]
    # Rounded up to a power of two: its exact length helps nobody
    form = f"like {_pattern(text)}" if len(text) <= _SHORT else f"of up to {1 << len(text).bit_length()} characters"
    return f"a text {form}{f', with {" and ".join(more)}' if more else ''}"


def _pattern(text: str) -> str:
    return "".join(
        "9" if each.isdigit() else "a" if each.isalpha() else " " if each.isspace() else each if each in _SIGNS else "?"
        for each in text
    )


def lines(parts: Iterable[Part]) -> list[str]:
    return [f"- {each.at}: {each.holds}" for each in parts]
