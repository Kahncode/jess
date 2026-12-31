"""
Jess's tools, for a script: `from library.jess import items_create`, once `NEEDS` names the tool.

Jess runs each call itself, under the rules of what started the script. Written for each run from the tools themselves:
no file of yours. Below what is here are the functions, one for each tool, with the types they take and give.
"""

import json
import os
import socket
import sys
import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, TypeAdapter
from pydantic_core import to_jsonable_python

_MOST_BYTES = 1_000_000
_REACHES = frozenset({"socket.connect", "subprocess.Popen", "os.exec", "os.fork", "os.forkpty", "os.posix_spawn"})


class RefusedError(Exception):
    """Jess didn't do it. `code` says why, `said` has all it answered."""

    def __init__(self, said: Mapping[str, Any]) -> None:
        more = [str(each) for each in said.get("problems", [])]
        super().__init__("\n".join([f"{said.get('error')}: {said.get('detail')}", *more]))
        self.code = str(said.get("error"))
        self.said = dict(said)


class AnswerGiven(BaseModel):
    """What you answered. `answer` None: you closed the question."""

    answer: str | None


class _View(BaseModel):
    model_config = ConfigDict(defer_build=True)


class _Here(threading.local):
    in_once = False
    # What is done in this `once` may have reached a service
    out = False


_here, _turn = _Here(), threading.Lock()
_open: list[Any] = []
# It may have reached a service: said with each message, as what comes after a question starts from the beginning
_reached = threading.Event()


def _watch(event: str, _: object) -> None:
    if event not in _REACHES:
        return
    if _here.in_once:
        _here.out = True
    else:
        _reached.set()


sys.addaudithook(_watch)


def _ask(message: dict[str, Any]) -> dict[str, Any]:
    line = json.dumps(to_jsonable_python({**message, "reached": _reached.is_set()})).encode() + b"\n"
    if len(line) > _MOST_BYTES:
        raise RefusedError({"error": "too_long", "detail": f"A call holds {_MOST_BYTES} bytes at most"})
    if (channel := os.environ.get("JESS_CHANNEL")) is None:
        raise RefusedError({"error": "no_jess", "detail": "Jess isn't there: give a stand-in for this in a test"})
    with _turn:
        if not _open:
            _open.append(socket.socket(fileno=int(channel)).makefile("rwb"))
        _open[0].write(line)
        _open[0].flush()
        said = json.loads(_open[0].readline() or b'{"error": "no_jess", "detail": "Jess is gone"}')
    if "error" in said:
        raise RefusedError(said)
    return said["content"]


def call(name: str, arguments: Mapping[str, object]) -> dict[str, Any]:
    """A tool by its name: for one of a service you connected. Jess's own have their functions below."""
    return _ask({"tool": name, "arguments": dict(arguments)})


def _read(kind: Any, said: dict[str, Any]) -> Any:  # noqa: ANN401 - each function says its own
    return TypeAdapter(kind).validate_python(said)


def decide[T: BaseModel](question: str, about: str, answer: type[T], *, careful: bool = False) -> T:
    """
    One narrow decision by a model, such as whether a text is an invoice, and its amount.

    `question` is written out in the script, and all that changes goes in `about`. `answer` has 10 fields at most, of
    plain types. `careful`: the main model, not the cheap one.
    """
    asked = {"question": question, "about": about, "answer": answer.model_json_schema(), "careful": careful}
    return answer.model_validate(_ask({"decide": asked}))


def once[T](name: str, do: Callable[[], T]) -> T:
    """What `do` gives, as JSON holds it. After a question, a script starts again: this isn't done again."""
    before = _ask({"once": name})
    if "done" in before:
        return before["done"]
    _here.in_once, _here.out = True, False
    try:
        done = do()
        said = _ask({"did": name, "value": done})["done"]
    except BaseException:
        # Not noted as done, and nobody can tell how far it went
        if _here.out:
            _reached.set()
        raise
    finally:
        _here.in_once = False
    return said


def now() -> datetime:
    """The same after a question as before it."""
    return datetime.fromisoformat(once("now", lambda: datetime.now(UTC).isoformat()))
