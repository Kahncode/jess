"""
The script that reads an app, run (tech §4.8): in the sandbox, with no network, and none of Jess's tools but its own four.

Of what went wrong only what code knows is told: a limit, the kind of the error with the line of the script, and the
codes of what Jess refused. Never the error's own words, which may be the app's.
"""

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from jess.commands.from_apps.kept import Fetched
from jess.commands.from_apps.shapes import Shape, merged, shape_of
from jess.commands.library.installing import installed
from jess.commands.library.recorded import Library
from jess.commands.runs.leases import HeldRun
from jess.library.bench import Bench
from jess.library.checks import command
from jess.library.failing import error_told
from jess.library.needing import BadNeedsError, Needs, all_needs
from jess.library.tree import Tree, script_path
from jess.sandbox.client import Ended, Limits, Program
from shared.sandbox_frames import Reason

TOOLS = frozenset({"import_app_keep", "import_app_read", "import_app_save", "import_app_where"})
NEEDS_TOLD = f"It needs import_app_read and import_app_keep, of {', '.join(sorted(TOOLS))}, and no package, host or key"
# One run of it. Longer than that, it goes on in another, where it was
LIMITS = Limits(seconds=1_500, memory_mb=1024)
_MOST_CALLS, _LOOKED_AT = 100_000, 5
# What it was told is its own doing. Any other refusal is of the app, of its connection or of Jess at this moment
_ITS_OWN = frozenset(
    {
        "invalid_arguments",
        "no_such_tool",
        "not_declared",
        "not_understood",
        "too_long",
        "too_many_calls",
        "tool_refused",
    }
)
_OUR_NAMES = frozenset(
    {"pieces", "kind", "id", "fields", "path", "text", "unread", "why", "counts", "place", "ids", "tool", "arguments"}
)


@dataclass
class Watched:
    """What passes between the script and Jess, for what is told of it once it ended."""

    calls: Any
    shapes: dict[str, Shape] = field(default_factory=dict)
    # Of its last call. None: it was answered
    refused: dict[str, Any] | None = None
    # The app itself couldn't, at its last call
    app_failed: bool = False
    _looked: dict[str, int] = field(default_factory=dict)

    async def __call__(self, line: bytes) -> bytes:
        try:
            asked = json.loads(line)
        except ValueError:
            asked = None
        if not isinstance(asked, dict) or asked.get("tool") not in TOOLS:
            # No question to a model: what the app says stays here
            self.refused = {"error": "not_understood", "detail": NEEDS_TOLD}
            return json.dumps(self.refused).encode()
        answer = await self.calls(line)
        said = json.loads(answer)
        self.refused = said if "error" in said else None
        self.app_failed = self.refused is None and said["content"].get("failed") is True
        if self.refused is None and asked["tool"] == "import_app_read" and not self.app_failed:
            self._look(str(asked["arguments"]["tool"]), said["content"])
        return answer

    def _look(self, tool: str, answer: dict[str, Any]) -> None:
        if self._looked.get(tool, 0) < _LOOKED_AT and not answer["cut"]:
            self._looked[tool] = self._looked.get(tool, 0) + 1
            shape = {"a file": None} if answer["is_file"] and not answer["text"] else shape_of(answer["text"])
            self.shapes[tool] = merged([self.shapes[tool], shape]) if tool in self.shapes else shape

    def told(self) -> str:
        """In code's words: of what doesn't fit, which of our own fields, and what is wrong with it."""
        if self.refused is None:
            return ""
        problems = [
            f"{'.'.join(each for each in map(str, one['where']) if each in _OUR_NAMES)}: {one['problem']}"
            for one in self.refused.get("problems", [])[:5]
        ]
        return "\n".join([f"Jess refused its last call: {self.refused['error']}.", *problems])


@dataclass(frozen=True)
class RanOnce:
    done: bool
    # More is kept than before
    went_on: bool
    # It isn't the script's doing: the code and the words of what the app or Jess said
    trouble: Mapping[str, Any] | None
    # What is wrong with the script, for the run that writes it
    fault: str | None
    shapes: Mapping[str, Shape]


def wrong_needs(name: str, tree: Tree) -> str | None:
    """What is wrong with what it says it needs. None: nothing."""
    try:
        needs = all_needs(script_path(name), tree)
    except BadNeedsError as error:
        return str(error)
    fits = {"import_app_read", "import_app_keep"} <= set(needs.tools) <= TOOLS
    return None if fits and needs == Needs(tools=needs.tools) else NEEDS_TOLD


async def run_once(held: HeldRun, library: Library, name: str, fetched: Fetched, *, patient: bool = True) -> RanOnce:
    """`patient`: what the app fails to give may come later. Off, once it failed often: the script asks it wrongly."""
    from jess.outside.gate import Gate  # noqa: PLC0415 - the tools and the sandbox's code use the commands
    from jess.sandbox.running import run_program  # noqa: PLC0415
    from jess.tools.registry import Call  # noqa: PLC0415
    from jess.tools.script_calls import ScriptCalls  # noqa: PLC0415

    path, tree = script_path(name), library.in_use
    await asyncio.to_thread(fetched.starts, str(library.version(path)))
    before = await asyncio.to_thread(fetched.size)
    call = Call(held, frozenset(), gate=Gate(held))
    calls = ScriptCalls(call, TOOLS, frozenset(), reaches=False, most_calls=_MOST_CALLS, keeps_journal=False)
    watched = Watched(calls)
    beside = {**await installed(Bench.of(held), tree), **tree, "given.json": b"{}"}
    files = {f".library/{each}": content for each, content in beside.items()}
    program = Program(command("run", name, "alone"), files, limits=LIMITS)
    ended = await run_program(program, for_chat=False, on_message=watched)
    went_on = await asyncio.to_thread(fetched.size) > before
    holds = patient and bool((await asyncio.to_thread(fetched.index)).kept)
    return _came_to(ended, watched, path, tree, went_on=went_on, holds=holds)


def _came_to(  # noqa: PLR0913 - how it ended, and what of it is known
    ended: Ended, watched: Watched, path: str, tree: Tree, *, went_on: bool, holds: bool
) -> RanOnce:
    trouble = fault = None
    done = ended.reason is Reason.FINISHED and ended.exit_code == 0
    if not done:
        refused = watched.refused
        if refused is not None and refused["error"] not in _ITS_OWN:
            trouble = refused
        elif watched.app_failed and holds:
            # It worked until then: what is kept isn't given up for an app that is down
            trouble = {"error": "app_failed", "detail": "The app couldn't give me what comes next"}
        elif ended.reason is Reason.TIME and went_on:
            trouble = {"error": "took_long", "detail": "There is a lot to read, so I go on in a moment", "seconds": 0}
        elif ended.reason is not Reason.FINISHED:
            fault = f"It was stopped at a limit: {ended.reason.value}"
        else:
            fault = error_told(ended.err.decode("utf-8", "replace"), path, tree)
        if fault is not None:
            fault = "\n".join(filter(None, [fault, watched.told()]))
    return RanOnce(done, went_on, trouble, fault, watched.shapes)
