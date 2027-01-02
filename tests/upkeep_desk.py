"""The weekly upkeep for a test: a library and skills, the routine's script, then its runs, with the model a test plays."""

from collections.abc import AsyncIterator, Collection
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from pydantic import BaseModel, ConfigDict

from jess.commands.library import changing
from jess.commands.library.recorded import Library
from jess.commands.runs.registry import Outcome
from jess.commands.upkeep.routine import the_routine
from jess.db.database import Database
from jess.library.bench import Bench
from jess.library.checks import Checked, Described
from jess.library.tree import Tree, is_script
from jess.settings import JessSettings
from tests.code_desk import code_desk
from tests.fake_openrouter import Reply, calls
from tests.library_desk import LibraryDesk, library_desk
from tests.routine_desk import RoutineDesk
from tests.skill_desk import SkillDesk, skill_desk

SAID = {"different": "One line first", "before": "Three paragraphs", "after": "Decided: the blue one"}


def mended(**said: Any) -> Reply:  # noqa: ANN401
    """What the model says of a group of skills. Nothing: they are fine."""
    answer: dict[str, Any] = SAID | said if said else {}
    return calls("final_result", **answer)


def tidied(*files: dict[str, Any], **said: Any) -> Reply:  # noqa: ANN401
    """What the model writes of a group of modules."""
    answer: dict[str, Any] = {"files": list(files), "why": "do it in one place"} | said
    return calls("final_result", **answer)


def adding(name: str, helper: str = "_read") -> list[dict[str, str]]:
    """A script with its test, and a helper of its own, which every script made here has."""
    script = f'''"""Counts the words of a {name}, however they are apart."""

from pydantic import BaseModel


class Given(BaseModel):
    text: str


class Answer(BaseModel):
    words: int


def run(given: Given) -> Answer:
    return Answer(words=len({helper}(given.text)))


def {helper}(text: str) -> list[str]:
    plain = text.replace("-", " ").replace("/", " ")
    return [each.strip(".,;") for each in plain.split() if each.strip(".,;")]
'''
    test = f"""from library.scripts.{name} import Given, run


def test_counts() -> None:
    assert run(Given(text="the blue-green one, then.")).words == {len(["the", "blue", "green", "one", "then"])}
"""
    return [
        {"path": f"library/scripts/{name}.py", "text": script},
        {"path": f"library/scripts/{name}_test.py", "text": test},
    ]


def sharing(name: str) -> dict[str, str]:
    """The same script, with the shared helper in the place of its own."""
    script = adding(name)[0]
    text = script["text"].partition("\n\ndef _read(")[0].replace("_read(", "read_words(")
    text = text.replace(
        "from pydantic import BaseModel\n",
        "from pydantic import BaseModel\n\nfrom library.shared.wording import read_words\n",
    )
    return {**script, "text": text}


SHARED = [
    {
        "path": "library/shared/wording.py",
        "text": '"""Reads the words of a text, however they are apart."""\n\n\ndef read_words(text: str) -> list[str]:\n'
        '    """Give each word without the marks around it."""\n'
        '    plain = text.replace("-", " ").replace("/", " ")\n'
        '    return [each.strip(".,;") for each in plain.split() if each.strip(".,;")]\n',
    },
    {
        "path": "library/shared/wording_test.py",
        "text": "from library.shared.wording import read_words\n\n\ndef test_reads() -> None:\n"
        '    assert read_words("one/two, three") == ["one", "two", "three"]\n',
    },
]


class _Given(BaseModel):
    model_config = ConfigDict(title="Given")
    text: str


class _Answer(BaseModel):
    model_config = ConfigDict(title="Answer")
    words: int


async def _adding_passed(
    _: Bench, files: Tree, changed: Collection[str], *_more: object, **_options: object
) -> Checked:
    """In the place of the real checks of `adding`'s scripts, with what they do take and give."""
    said = Described(takes=_Given.model_json_schema(), gives=_Answer.model_json_schema(mode="serialization"))
    return Checked(files, (), {path: said for path in changed if is_script(path)})


async def all_passed(_: Bench, library: Library) -> Checked:
    """In the place of checking everything in use again."""
    return Checked(library.in_use)


@dataclass
class Upkeep:
    skills: SkillDesk
    library: LibraryDesk

    @property
    def routines(self) -> RoutineDesk:
        return self.skills.routines

    async def write(self, *files: dict[str, str]) -> None:
        async with self.library.code.run() as held:
            wrote = await self.library.write(held, list(files))
            assert wrote.status == "done", wrote

    async def write_as_passed(self, *files: dict[str, str]) -> None:
        """Those of `adding`, without the seconds the real checks take."""
        with pytest.MonkeyPatch.context() as patched:
            patched.setattr(changing, "check", _adding_passed)
            await self.write(*files)

    async def sunday(self, *answers: Any) -> Outcome:  # noqa: ANN401
        """The routine's script, then its runs. `answers`: the model's, one for each call, all of them taken."""
        outside = self.skills.outside
        outside.answers, asked = list(answers), len(outside.calls)
        async with self.routines.chats.work.transaction() as session:
            outcome = await (await the_routine(session)).script(session)
        await self.routines.work()
        ended = await self.library.rows("SELECT result, output FROM runs WHERE kind = 'model' ORDER BY id DESC LIMIT 2")
        assert len(outside.calls) - asked == len(answers), ended
        return outcome

    async def ended(self) -> list[tuple[str, str]]:
        """How the two last runs did: the scripts', then the skills'."""
        query = "SELECT result, output FROM runs WHERE kind = 'model' ORDER BY id DESC LIMIT 2"
        return [(each["result"], each["output"]) for each in reversed(await self.library.rows(query))]

    async def in_use(self) -> dict[str, bytes]:
        return dict((await self.library.library()).in_use)

    async def lines(self) -> list[dict[str, Any]]:
        """Activity's, of what the upkeep did, newest first."""
        return await self.library.rows(
            "SELECT id, summary FROM change_sets WHERE id IN (SELECT change_set_id FROM runs WHERE kind = 'model')"
            " AND EXISTS (SELECT 1 FROM changes WHERE change_set_id = change_sets.id) ORDER BY id DESC"
        )

    async def said(self) -> dict[str, Any]:
        """Activity's last entry that says a change in words."""
        entries = (await self.routines.chats.read("/activity"))["entries"]
        return next(each for each in entries if each["own_changes"])

    async def undo(self) -> None:
        (line, *_) = await self.lines()
        await self.routines.undo({"change_set_id": line["id"]})


@asynccontextmanager
async def upkeep_desk(  # noqa: PLR0913 - what stands around it
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    real_checks: bool = False,
) -> AsyncIterator[Upkeep]:
    assert settings.data.root is not None
    async with skill_desk(settings, database, user_id, folder, monkeypatch) as skills:
        chats = skills.routines.chats
        async with (
            code_desk(settings, chats.work, chats.models.secrets, folder, monkeypatch) as code,
            library_desk(code, settings.data.root, monkeypatch, real_checks=real_checks) as library,
        ):
            yield Upkeep(skills, library)
