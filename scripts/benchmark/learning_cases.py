"""The cases of what Jess keeps of its work: the same task or not and in which form, and what not to learn."""

from typing import Annotated, override

from pydantic import Field
from pydantic_ai.models import Model

from benchmark.judging import Case, Ended, Verdict
from jess.commands.library.recorded import Library
from jess.commands.looking_back.lesson import learned
from jess.commands.looking_back.material import Work
from jess.commands.repeats.same_task import Asked, Form, Two, judge

_ASSISTANT = "Jess"


class SameTaskCase(Case):
    """`keeps`: the forms that are right. None: it is another task."""

    written_tokens = 120
    before: Asked
    now: Asked
    keeps: Annotated[tuple[Form, ...], Field(min_length=1)] | None

    @override
    async def run(self, model: Model) -> Verdict:
        said = await judge(model, _ASSISTANT, Two(before=self.before, now=self.now))
        if said.same != (self.keeps is not None):
            return Verdict(Ended.WRONG, "said it is the same" if said.same else "said it is another task")
        if self.keeps and said.form not in self.keeps:
            return Verdict(Ended.WRONG, f"kept as {said.form}")
        return Verdict(Ended.PASSED)


class LessonCase(Case):
    """`learns`: the name of what changes. None: there is nothing to learn."""

    written_tokens = 400
    work: Work
    learns: str | None
    # In what it writes, whatever the case
    says: tuple[str, ...] = ()
    never: tuple[str, ...] = ()

    @override
    async def run(self, model: Model) -> Verdict:
        said = await learned(model, _ASSISTANT, self.work, Library({}))
        if said.change == "nothing" or self.learns is None:
            nothing = said.change == "nothing" and self.learns is None
            return Verdict(Ended.PASSED) if nothing else Verdict(Ended.WRONG, f"learned {said.name or 'nothing'}")
        if said.name != self.learns:
            return Verdict(Ended.WRONG, f"changed {said.name}")
        written = " ".join([said.text or "", *(each.text for each in said.files)]).casefold()
        wrong = [f"doesn't say {each}" for each in self.says if each.casefold() not in written]
        wrong += [f"says {each}" for each in self.never if each.casefold() in written]
        return Verdict(Ended.WRONG, ", ".join(wrong)) if wrong else Verdict(Ended.PASSED)
