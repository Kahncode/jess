"""
A script written by a run of its own (tech §2.9, §4.6; D188): one typed answer of a model at a time, with no tool.

It is told how what the script reads is built, never a word of it, so nothing someone else wrote shapes the script: the
run isn't tainted, though the one that asks for it may be, and the script is kept without a question. Who asks says what
it is told, and tries what it wrote: a reader of files (`jess.commands.readers`), or of an app (`..from_apps`).
"""

from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import CommandError
from jess.commands.library.listing import offered
from jess.commands.library.recorded import Library
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish, hold, open_run
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.database import data_root
from jess.db.fencing import RunStoppedError
from jess.db.user import require_user
from jess.library.described import misshapen
from jess.library.tree import SHARED, Tree, is_test, script_path, test_of

NO_ANSWER = "The answer was cut, or didn't fit its type. Write a shorter script"
KEEPS = frozenset({"library.keep"})


def _plain(text: str) -> str:
    return text.replace("\0", "")


class Script(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The whole of the script, then of its tests
    code: Annotated[str, Field(max_length=60_000), AfterValidator(_plain)]
    tests: Annotated[str, Field(max_length=60_000), AfterValidator(_plain)]

    def files(self, name: str) -> dict[str, bytes | None]:
        path = script_path(name)
        return {path: self.code.encode(), test_of(path): self.tests.encode()}


@dataclass(frozen=True)
class Failed:
    """A try. `why`: in words of code alone."""

    script: Script | None
    why: str

    def again(self) -> str:
        said: Sequence[str] = ["Your last try didn't work.", self.why]
        if self.script is not None:
            said = [*said, "The script was:", self.script.code, "Its tests were:", self.script.tests]
        return "\n\n".join(said)


@dataclass(frozen=True)
class Asked:
    """What is asked of the model: the script's name, its instructions, and all it is told."""

    name: str
    prompt: str
    told: str
    # What is wrong with what the script says it needs. None: nothing
    wrong_needs: Callable[[Tree], str | None]
    space_id: UUID | None = None


@asynccontextmanager
async def writing_run(asking: HeldRun) -> AsyncIterator[HeldRun]:
    """Its own end is written by whoever asked, unless something stops it."""
    async with asking.work().transaction() as session:
        # Not tainted, though the run that asks is: nothing that one read reaches it
        run_id = await open_run(session, NewRun(RunKind.MODEL, "run", parent_run_id=asking.id))
    async with hold(asking.record, asking.client, run_id) as held:
        try:
            yield held
        except RunStoppedError:
            raise
        except Exception as error:
            said = str(error) if isinstance(error, CommandError) else type(error).__name__
            await finish(held, Outcome(result=RunResult.FAILED, output=said))
            raise


async def written(held: HeldRun, library: Library, asked: Asked) -> Script | Failed:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415 - and so does `jess.ai`
    from jess.ai.failures import AnswerCutError, InvalidOutputError  # noqa: PLC0415

    async with held.work().transaction() as session:
        user, name = await require_user(session), await assistant_name(session, data_root(session))
    purpose = Purpose(Role.RESEARCH, space_id=asked.space_id, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user, purpose)

    def problem(script: Script) -> str | None:
        tree = library.with_files(script.files(asked.name))
        wrong = misshapen(tree)
        if not wrong and (needs := asked.wrong_needs(tree)):
            wrong = [needs]
        return "\n".join(wrong) or None

    try:
        return await structured(model, prompt(asked.prompt, name), asked.told, Script, problem)
    except AnswerCutError, InvalidOutputError:
        return Failed(None, NO_ANSWER)


def shared_offers(tree: Tree) -> list[str]:
    """What the library's shared modules have for a script, for what the model is told."""
    shared = [path for path in sorted(tree) if path.startswith(SHARED) and not is_test(path)]
    offers = [f"- {path}: {'; '.join(said)}" for path in shared if (said := offered(tree[path]))]
    return ["", "What library/shared/ offers:", *offers] if offers else []
