"""
The schemas of an OpenAPI file, as a tool's arguments: each reference written out, to a depth, and only what helps.

A schema may hold itself, and a file may be made to grow without end when it is written out: what is written is counted.
"""

import json
from collections.abc import Mapping
from typing import Any

from jess.commands.mcp.apis.proposal import LONGEST_OPERATION

_KEPT = ("type", "format", "enum", "const", "default", "minimum", "maximum", "maxLength", "maxItems", "pattern")
_SEVERAL = ("anyOf", "oneOf", "allOf")
_DESCRIPTION, _MOST_VALUES = 300, 60
_DEPTHS = (6, 3, 2, 1)
_MOST_PARTS = 1_500
_REFERENCES = 20


class TooLargeError(ValueError):
    pass


def resolved(document: Mapping[str, Any], node: Any) -> dict[str, Any]:  # noqa: ANN401 - as the file has it
    """What it refers to in the same file. Empty: nothing usable is there."""
    for _ in range(_REFERENCES):
        if not isinstance(node, dict):
            return {}
        if not isinstance(to := node.get("$ref"), str):
            return node
        if not to.startswith("#/"):
            return {}
        node = document
        for part in to[2:].split("/"):
            key = part.replace("~1", "/").replace("~0", "~")
            node = node.get(key) if isinstance(node, dict) else None
    return {}


def written_out(document: Mapping[str, Any], schema: Any) -> dict[str, Any]:  # noqa: ANN401
    """As deep as it fits, and at least what kind it is."""
    for depth in _DEPTHS:
        try:
            found = _Writer(document).write(schema, depth)
            if len(json.dumps(found, allow_nan=False)) <= LONGEST_OPERATION // 2:
                return found
        except TooLargeError, ValueError:
            continue
    kind = resolved(document, schema).get("type")
    return {"type": kind} if isinstance(kind, str) else {}


class _Writer:
    def __init__(self, document: Mapping[str, Any]) -> None:
        self._document = document
        self._parts = 0

    def write(self, node: Any, depth: int) -> dict[str, Any]:  # noqa: ANN401
        self._parts += 1
        if self._parts > _MOST_PARTS:
            raise TooLargeError
        schema = resolved(self._document, node)
        found = {name: _json(schema[name]) for name in _KEPT if name in schema}
        if isinstance(values := found.get("enum"), list):
            found["enum"] = values[:_MOST_VALUES]
        if isinstance(about := schema.get("description"), str):
            found["description"] = about[:_DESCRIPTION]
        if depth <= 0:
            return found
        if isinstance(fields := schema.get("properties"), dict):
            written = {str(name): self.write(each, depth - 1) for name, each in fields.items() if self._is_given(each)}
            found["properties"] = written
            needed = schema.get("required")
            found["required"] = [each for each in needed if each in written] if isinstance(needed, list) else []
        if "items" in schema:
            found["items"] = self.write(schema["items"], depth - 1)
        for name in _SEVERAL:
            if isinstance(several := schema.get(name), list):
                found[name] = [self.write(each, depth - 1) for each in several]
        return found

    def _is_given(self, field: Any) -> bool:  # noqa: ANN401
        """Not one the service fills in itself."""
        return resolved(self._document, field).get("readOnly") is not True


def _json(value: Any) -> Any:  # noqa: ANN401
    """A date in a YAML file is one of Python's."""
    return json.loads(json.dumps(value, default=str))
