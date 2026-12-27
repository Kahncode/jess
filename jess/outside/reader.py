"""
The reader (tech §1.3): the run that turns a text from outside into a typed report, with no tools and no way out.

It reads private data and someone else's words, so all it can do is answer. Code acts on its typed fields; its free
text stays someone else's: whoever keeps it marks it as from outside, with its source.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from pydantic import BaseModel
from pydantic_ai.messages import BinaryContent, UserContent
from pydantic_ai.models import Model
from sqlalchemy import select

from jess.agents.structured import structured
from jess.commands.decisions.beside import FoundIn
from jess.commands.injection.checked import Verdict
from jess.commands.layer import CommandError
from jess.commands.runs.leases import HeldRun, RunKind
from jess.db.time_models import Run
from jess.outside.gate import Gate


class HeldBackError(CommandError):
    """It seems to give Jess orders: no model but the classifier read it, and a card shows it."""

    code = "held_back"

    def __init__(self) -> None:
        super().__init__("This text seems to give me orders. I took nothing from it")


class UncheckedError(CommandError):
    code = "unchecked"

    def __init__(self) -> None:
        super().__init__("I couldn't check this text for orders to me, so I haven't read it")


class NotAReaderError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Only a tainted run of one model call, with no tools, reads a text from outside")


@dataclass(frozen=True)
class Material:
    """A text, or a picture. Nothing can look for orders in a picture before a model sees it: its words taint alone."""

    found_in: FoundIn
    # What it is, for the model: "What they shared"
    label: str
    content: str | BinaryContent


async def read_outside[T: BaseModel](  # noqa: PLR0913 - what a model is asked
    held: HeldRun,
    model: Model,
    instructions: str,
    material: Material,
    output: type[T],
    *,
    beside: str,
    problem: Callable[[T], str | None] = lambda _: None,
) -> T:
    """`beside`: what the model is told of yours, already marked where it is someone else's."""
    await _check_reader(held)
    said: Sequence[UserContent]
    if isinstance(material.content, str):
        gate = Gate(held)
        verdict = (await gate.verdicts({material.found_in: [material.content]}))[material.found_in]
        if verdict is not Verdict.CLEAR:
            raise HeldBackError if verdict is Verdict.HELD else UncheckedError
        said = [beside, f"{material.label}:\n{gate.say(material.content, verdict)}"]
    else:
        said = [beside, f"{material.label}:", material.content]
    return await structured(model, instructions, said, output, problem)


async def read_several[T: BaseModel](  # noqa: PLR0913 - what a model is asked
    held: HeldRun,
    model: Model,
    instructions: str,
    materials: Sequence[Material],
    output: type[T],
    *,
    beside: str,
    problem: Callable[[T, Sequence[int]], str | None],
) -> tuple[T | None, list[Verdict]]:
    """
    Several texts in one call, each under its label and its number, from 0, and the verdict on each.

    Those held back or not checked are left out: `problem` gets the numbers of the others. With none left, no model is
    asked. Raises the `ModelCallError` that stopped the check when nothing could be checked.
    """
    await _check_reader(held)
    gate = Gate(held)
    texts = {each.found_in: [each.content] for each in materials if isinstance(each.content, str)}
    known = await gate.verdicts(texts)
    verdicts = [known[each.found_in] for each in materials]
    clear = [number for number, verdict in enumerate(verdicts) if verdict is Verdict.CLEAR]
    if not clear:
        if gate.stopped is not None:
            raise gate.stopped
        return None, verdicts
    shown = [f"{materials[at].label}:\n{gate.say(str(materials[at].content), Verdict.CLEAR)}" for at in clear]
    said = [beside, *(f"Number {at}. {each}" for at, each in zip(clear, shown, strict=True))]
    return await structured(model, instructions, said, output, lambda answer: problem(answer, clear)), verdicts


async def read_numbered[T: BaseModel](  # noqa: PLR0913 - what a model is asked
    held: HeldRun,
    model: Model,
    instructions: str,
    found_in: FoundIn,
    output: type[T],
    *,
    texts: Sequence[tuple[str, str]],
    beside: str,
    problem: Callable[[T], str | None],
) -> T:
    """
    One text in passages. Each comes as it is checked, the same as a tool quotes it, and as it is shown.

    Shown, it is the same words, with the numbers that code puts before its sentences. Raises as `read_outside` does.
    """
    await _check_reader(held)
    gate = Gate(held)
    verdict = (await gate.verdicts({found_in: [checked for checked, _ in texts]}))[found_in]
    if verdict is not Verdict.CLEAR:
        raise HeldBackError if verdict is Verdict.HELD else UncheckedError
    said = [beside, *(gate.say(shown, verdict) for _, shown in texts)]
    return await structured(model, instructions, said, output, problem)


async def _check_reader(held: HeldRun) -> None:
    async with held.record.transaction() as session:
        tainted = (await session.execute(select(Run.tainted).where(Run.id == held.id))).scalar_one()
    if held.kind is not RunKind.MODEL or held.grants or not tainted:
        raise NotAReaderError
