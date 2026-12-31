"""Which functions, and which texts, are nearly the same: found by code, before any model is asked (tech §4.6)."""

import ast
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher

from jess.commands.library.listing import words_in
from jess.library.graph import parsed

# Parts of a function's code: below, two look the same by chance
_SHORTEST = 12
_NEARLY = 0.85


@dataclass(frozen=True)
class Function:
    name: str
    # Its code as a list of its parts, where what it calls its own values doesn't count
    parts: tuple[str, ...]


def functions_of(content: bytes) -> list[Function]:
    """Those of a module, but the ones too short to compare."""
    code = parsed(content)
    found = [
        Function(each.name, tuple(_parts(each)))
        for each in (code.body if code is not None else ())
        if isinstance(each, ast.FunctionDef | ast.AsyncFunctionDef)
    ]
    return [each for each in found if len(each.parts) >= _SHORTEST]


def _parts(function: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[str]:
    own = {each.arg for each in ast.walk(function) if isinstance(each, ast.arg)}
    own |= {each.id for each in ast.walk(function) if isinstance(each, ast.Name) and isinstance(each.ctx, ast.Store)}
    numbered: dict[str, int] = {}
    body = function.body[1:] if ast.get_docstring(function) is not None else function.body
    for statement in [function.args, *body]:
        for each in _in_order(statement):
            if isinstance(each, ast.Name | ast.arg):
                name = each.id if isinstance(each, ast.Name) else each.arg
                yield f"own {numbered.setdefault(name, len(numbered))}" if name in own else name
            elif isinstance(each, ast.Attribute):
                yield f".{each.attr}"
            elif isinstance(each, ast.Constant):
                yield repr(each.value)
            elif not isinstance(each, ast.expr_context):
                yield type(each).__name__


def _in_order(node: ast.AST) -> Iterator[ast.AST]:
    """As it is read, from the outside in."""
    yield node
    for each in ast.iter_child_nodes(node):
        yield from _in_order(each)


def nearly_the_same(one: Function, other: Function) -> bool:
    if one.parts == other.parts:
        return True
    compared = SequenceMatcher(None, one.parts, other.parts, autojunk=False)
    return compared.quick_ratio() >= _NEARLY and compared.ratio() >= _NEARLY


def share_most_words(one: str, other: str, part: float) -> bool:
    """`part`: how many of the words of both are in each, from 0 to 1."""
    words, others = words_in(one), words_in(other)
    return bool(words and others) and len(words & others) >= part * len(words | others)
