"""
`library/jess.py` (tech §4.6, D166): Jess's tools as typed functions, written from the tools' own types.

It goes with each check and each run, and is no file of the library: it is always this release's. Its first part is
`programs/toolbox.py`. A tool takes a typed dictionary, and gives a Pydantic model.
"""

import keyword
from collections.abc import Iterable, Iterator, Mapping
from functools import cache
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from jess.library.checks import program

if TYPE_CHECKING:
    # The tools use the library
    from jess.tools.registry import Tool

PATH = "library/jess.py"
type _Schema = Mapping[str, Any]
_REF = "#/$defs/"
_PLAIN = {"string": "str", "integer": "int", "number": "float", "boolean": "bool", "null": "None"}
_FORMATS = {"date": "_dt.date", "date-time": "_dt.datetime", "time": "_dt.time", "uuid": "_uuid.UUID"}
_IMPORTS = """
import datetime as _dt  # noqa: E402
import uuid as _uuid  # noqa: E402
from typing import Literal, Required, TypedDict, Unpack  # noqa: E402
"""


@cache
def toolbox() -> bytes:
    return f"{program('toolbox')}{_IMPORTS}{_code(_tools())}".encode()


@cache
def function_of(name: str) -> str | None:
    """How a script calls the tool, with the types it takes and gives, for whoever writes one. None: no script may."""
    named = [each for each in _tools() if each.name == name]
    return _code(named) if named else None


def _tools() -> list[Tool]:
    from jess.tools.in_scripts import for_scripts  # noqa: PLC0415 - as above

    return for_scripts()


def _code(tools: Iterable[Tool]) -> str:
    tools = list(tools)
    gives = {each.name: () if each.waits else _answers(each) for each in tools}
    # Two sets of types: what a tool takes, where the texts of dates do too, and what it gives
    taken, takes = models_json_schema(_each_once((each.arguments, "validation") for each in tools))
    given, answers = models_json_schema(
        _each_once((kind, "serialization") for each in tools for kind in gives[each.name])
    )
    said = [*_types(takes, taken=True), *_types(answers, taken=False)]
    for each in tools:
        kind = _type(taken[each.arguments, "validation"], taken=True)
        back = " | ".join(_type(given[one, "serialization"], taken=False) for one in gives[each.name])
        said.append(_function(each, kind, back or "AnswerGiven"))
    return "\n".join(["", *said, ""])


def _answers(tool: Tool) -> tuple[type[BaseModel], ...]:
    if tool.answers is None:
        msg = f"{tool.name} doesn't say what it answers"
        raise TypeError(msg)
    return tool.answers if isinstance(tool.answers, tuple) else (tool.answers,)


def _each_once[T](pairs: Iterable[T]) -> list[T]:
    return list(dict.fromkeys(pairs))


def _function(tool: Tool, takes: str, gives: str) -> str:
    return (
        f"\ndef {tool.name}(**given: Unpack[{takes}]) -> {gives}:\n"
        f"    {_text(tool.description)}\n"
        f"    return _read({gives}, call({tool.name!r}, given))\n"
    )


def _types(schema: _Schema, *, taken: bool) -> Iterator[str]:
    for name, each in schema.get("$defs", {}).items():
        named = _name(name, taken=taken)
        if "properties" not in each and each.get("type") != "object":
            yield f"\ntype {named} = {_type(each, taken=taken)}"
            continue
        required = each.get("required", [])
        yield f"\n\nclass {named}({'TypedDict, total=False' if taken else '_View'}):"
        fields = each.get("properties", {})
        for field, about in fields.items():
            if keyword.iskeyword(field) or field.startswith("_"):
                msg = f"{name}.{field} can't be the name of a field in a script"
                raise ValueError(msg)
            kind = _type(about, taken=taken)
            if taken:
                yield f"    {field}: {f'Required[{kind}]' if field in required else kind}"
            else:
                yield f"    {field}: {kind}"
        if not fields:
            yield "    pass"


def _name(name: str, *, taken: bool) -> str:
    # Two of one name are told apart by their modules
    return f"{name.replace('__', '_').lstrip('_')}{'Given' if taken else ''}"


def _type(schema: _Schema, *, taken: bool) -> str:  # noqa: PLR0911 - one for each form
    if "$ref" in schema:
        return _name(str(schema["$ref"]).removeprefix(_REF), taken=taken)
    if several := schema.get("anyOf") or schema.get("oneOf"):
        return " | ".join(_each_once(_type(each, taken=taken) for each in several))
    if "enum" in schema or "const" in schema:
        return f"Literal[{', '.join(repr(each) for each in schema.get('enum', [schema.get('const')]))}]"
    if schema.get("type") == "array":
        return f"list[{_type(schema.get('items', {}), taken=taken)}]"
    if schema.get("type") == "object":
        more = schema.get("additionalProperties")
        return f"dict[str, {_type(more, taken=taken) if isinstance(more, dict) else 'Any'}]"
    if (form := _FORMATS.get(schema.get("format", ""))) is not None:
        return f"{form} | str" if taken else form
    return _PLAIN.get(schema.get("type", ""), "Any")


def _text(words: str) -> str:
    return repr(" ".join(words.split()))
