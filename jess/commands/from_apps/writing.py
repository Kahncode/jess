"""
The script that reads an app, written (tech §4.8, D188): once for an app and a part of it, then kept in the library.

The model that writes it gets the app's reading tools as you accepted them, what you asked for in your words, and how the
app's answers are built (`shapes`). Never what they say: so it isn't tainted, and what it writes is kept without a
question.
"""

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from jess.commands.from_apps.reading import AppBusyError, given, paced_use
from jess.commands.from_apps.running import wrong_needs
from jess.commands.from_apps.shapes import Shape, said, shape_of
from jess.commands.library.changing import Wanted, checked, keep
from jess.commands.library.recorded import Library
from jess.commands.library.writing_alone import KEEPS, Asked, Failed, told_of_shared, written
from jess.commands.mcp.using import Usable
from jess.commands.runs.apart import run_apart
from jess.commands.runs.leases import HeldRun, finish
from jess.commands.runs.registry import Outcome, RunResult
from jess.library.bench import Bench
from jess.library.tree import script_path

# Answers of a model for one script, its checks included
_TRIES = 3
_SAMPLED, _LONGEST_TOLD = 8, 60_000
_IMPORTER = re.compile(r"import_of_[a-z0-9_]+_[0-9a-f]{8}")


def is_importer(script: str) -> bool:
    return _IMPORTER.fullmatch(script) is not None


@dataclass(frozen=True)
class Source:
    """The app as an import reads it."""

    server_id: UUID
    service: str
    space_id: UUID
    # In your words. None: all of it
    bring: str | None

    @property
    def script(self) -> str:
        """One for each part you ask for, so that the same words later use the same one."""
        what = hashlib.sha256(f"{self.server_id}\n{(self.bring or '').strip().casefold()}".encode()).hexdigest()[:8]
        slug = re.sub(r"[^a-z0-9]+", "_", self.service.lower()).strip("_")[:30] or "app"
        return f"import_of_{slug}_{what}"


async def sampled(held: HeldRun, reads: Mapping[str, Usable]) -> dict[str, Shape]:
    """How the answers of the first tools that need no argument are built. One that fails tells nothing."""
    found: dict[str, Shape] = {}
    free = [each for each in reads.values() if not each.pin.input.get("required")]
    for tool in free[:_SAMPLED]:
        try:
            answer = given(await paced_use(held.record, held.client, tool, {}))
        except AppBusyError:
            break
        if not answer.failed:
            found[tool.name] = shape_of(answer.text)
    return found


async def write_script(  # noqa: PLR0913, PLR0917 - what it is told, each part by its own name
    reading: HeldRun,
    library: Library,
    source: Source,
    reads: Mapping[str, Usable],
    shapes: Mapping[str, Shape],
    failed: Failed | None,
    like: str | None,
) -> Library | None:
    """The library with it, once it passed its checks. `like`: one for another part of the app. None: no try passed."""
    told = _told(library, source, reads, shapes, like)
    # Not tainted, though the run that asks is: nothing the app says reaches it
    async with run_apart(reading) as held:
        for _ in range(_TRIES):
            asked = told if failed is None else f"{told}\n\n{failed.again()}"
            tried = await _try(held, library, source, asked)
            if isinstance(tried, Library):
                await finish(held, Outcome(result=RunResult.DELIVER, output=f"Wrote {source.script}"))
                return tried
            failed = tried
        await finish(held, Outcome(result=RunResult.FAILED, output=f"Wrote no script in {_TRIES} tries"))
    return None


async def _try(held: HeldRun, library: Library, source: Source, told: str) -> Library | Failed:
    name = source.script
    asked = Asked(name, "write-importer", told, lambda tree: wrong_needs(name, tree), source.space_id)
    if isinstance(script := await written(held, library, asked), Failed):
        return script
    bench, files = Bench.of(held), script.files(name)
    result = await checked(bench, library, files, tidy=True)
    if not result.passed:
        return Failed(script, "\n\n".join(result.problems))
    wanted = Wanted(files, f"read {source.service} for an import", source.space_id)
    kept, _ = await keep(bench, held.work(KEEPS), wanted, library, made=result)
    return kept


def _told(
    library: Library, source: Source, reads: Mapping[str, Usable], shapes: Mapping[str, Shape], like: str | None
) -> str:
    path = script_path(source.script)
    bring = "All that is the user's in it." if source.bring is None else f"What the user asked for: {source.bring}"
    lines = [
        f"Write {path}, whose tests import library.scripts.{source.script}.",
        f"The app: {source.service}. {bring}",
        "",
        "Its tools that read, as the app describes them:",
    ]
    left = _LONGEST_TOLD
    for name, tool in reads.items():
        about = {"tool": name, "title": tool.pin.title, "does": tool.pin.description, "takes": tool.pin.input}
        if name in shapes:
            about["gives"] = said(shapes[name])
        line = json.dumps(about, ensure_ascii=False)
        # One described at length is still named
        line = line if len(line) <= left else json.dumps({"tool": name, "title": tool.pin.title}, ensure_ascii=False)
        left -= len(line)
        lines.append(line)
    if like is not None:
        code = library.in_use[script_path(like)].decode()
        lines += ["", "This one reads another part of the same app. Use its kinds, ids, fields and paths:", code]
    return "\n".join([*lines, *told_of_shared(library.in_use)])
