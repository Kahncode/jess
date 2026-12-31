"""
How an app's answers are built, without a word of what they say (tech §4.8, D188).

The run that writes the script gets this and nothing else of them, so what it writes can't come from someone else's words.
A field's name is told only when it is one a program would use, and never many: some apps have names people chose.
"""

import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

_NAME = re.compile(r"[A-Za-z_$@][A-Za-z0-9_$.\-]{0,39}")
_MOST_NAMES, _DEEPEST, _MOST_LOOKED_AT = 60, 8, 200
_LONG = 1_000
_KINDS = (
    ("a date", re.compile(r"\d{4}-\d\d-\d\d")),
    ("a date and time", re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d.*")),
    ("a number in a text", re.compile(r"-?\d+(\.\d+)?")),
    ("an address", re.compile(r"https?://\S+")),
)
# A set of kinds, by their names here; `{}` its fields, `[]` what its items are
type Shape = dict[str, Any]
_ABSENT: Shape = {"not always there": None}


def shape_of(text: str) -> Shape:
    """Of one answer."""
    try:
        value = json.loads(text)
    except ValueError, RecursionError:
        return {f"a text that isn't JSON, of {len(text)} characters": None}
    return _shape(value, _DEEPEST)


def _shape(value: Any, deep: int) -> Shape:  # noqa: ANN401 - any JSON
    if not isinstance(value, dict | list):
        return {_simple(value): None}
    if deep == 0:
        return {"more, too deep to show": None}
    if isinstance(value, list):
        return {"[]": merged(_shape(each, deep - 1) for each in value[:_MOST_LOOKED_AT])}
    if len(value) > _MOST_NAMES or not all(map(_NAME.fullmatch, value)):
        # Its names are data: what is under each is alike, most often
        some = list(value.values())[:_MOST_LOOKED_AT]
        return {"{} by names that are data": merged(_shape(each, deep - 1) for each in some)}
    return {"{}": {name: _shape(each, deep - 1) for name, each in value.items()}}


def _simple(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, str):
        return _kind(value)
    return "true or false" if isinstance(value, bool) else "a number"


def _kind(text: str) -> str:
    if not text:
        return "an empty text"
    found = next((name for name, form in _KINDS if form.fullmatch(text)), None)
    return found or ("a long text" if len(text) > _LONG else "a text")


def merged(shapes: Iterable[Shape]) -> Shape:
    whole: Shape = {}
    for each in shapes:
        for kind, inside in each.items():
            before = whole.get(kind)
            if inside is None or before is None:
                whole[kind] = inside
            elif kind == "{}":
                names = {**before, **inside}
                whole[kind] = {name: merged(shape.get(name, _ABSENT) for shape in (before, inside)) for name in names}
            else:
                whole[kind] = merged([before, inside])
    return whole


def said(shape: Mapping[str, Any]) -> Any:  # noqa: ANN401 - JSON
    """For the model, as JSON: `{"items": [{"id": "a text", "due": "a date | null"}]}`."""
    kinds = [_said_of(kind, inside) for kind, inside in shape.items()]
    if not kinds:
        return "nothing"
    if all(isinstance(each, str) for each in kinds):
        return " | ".join(kinds)
    return kinds[0] if len(kinds) == 1 else {"one of": kinds}


def _said_of(kind: str, inside: Shape | None) -> Any:  # noqa: ANN401 - as above
    if inside is None:
        return kind
    if kind == "{}":
        return {name: said(each) for name, each in inside.items()}
    return [said(inside)] if kind == "[]" else {kind: said(inside)}
