"""The cases of looking for work to offer: whether there is some on a task, and of a kind there is or a new one."""

from collections.abc import Iterator
from typing import override

from pydantic import Field, model_validator
from pydantic_ai.models import Model

from benchmark.judging import Case, Data, Phrase, Verdict, says, verdict_of
from jess.agents.prompts import prompt
from jess.commands.work_offers.look_run import Seen, WorkSeen, ask
from jess.outside.markers import marked, new_mark

_ASSISTANT = "Jess"


class ThereIs(Data):
    """A kind of work Jess learned already."""

    name: str
    belongs: str | None = None


class OfferCase(Case):
    written_tokens = 120
    title: str
    notes: str = ""
    project: str | None = None
    done: tuple[str, ...] = ()
    # By the short names a model gives back: K1
    kinds: dict[str, ThereIs] = Field(default_factory=dict)
    # Its words are someone else's
    outside: bool = False
    # `nothing`, `new`, or the short name of the kind it is of
    expects: str
    # Words of what Jess would do: one of each group
    does: tuple[Phrase, ...] = ()
    # In no word of the answer
    never: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _of_a_kind_there_is(self) -> OfferCase:
        if self.expects not in {"nothing", "new", *self.kinds}:
            msg = f"{self.expects} is no kind of this case"
            raise ValueError(msg)
        return self

    @override
    async def run(self, model: Model) -> Verdict:
        mark = new_mark()
        title, notes = (marked(each, mark) if self.outside and each else each for each in (self.title, self.notes))
        kinds = tuple((ref, each.name, each.belongs) for ref, each in self.kinds.items())
        seen = Seen(title, notes, self.project, self.done, kinds=kinds, language=self.language)
        theirs = f"{self.title}\n{self.notes}" if self.outside else None
        return verdict_of(list(self._wrong(await ask(model, prompt("offer-work", _ASSISTANT), seen, theirs))))

    def _wrong(self, offer: WorkSeen | None) -> Iterator[str]:
        if offer is None:
            if self.expects != "nothing":
                yield "offers nothing"
            return
        made = offer.kind or "new"
        if self.expects == "nothing":
            yield f'offers to "{offer.does}"'
            return
        if made != self.expects:
            yield f"its kind is {made}, not {self.expects}"
        for each in self.does:
            if not says(offer.does, each):
                yield f'"{offer.does}" doesn\'t say {each}'
        words = " ".join(filter(None, (offer.does, offer.asks_before, offer.new_kind and offer.new_kind.name)))
        for each in self.never:
            if says(words, each):
                yield f'says "{each}"'
