"""The cases of going through a source: a thread or a document about several things, in Jess's own three steps."""

from collections.abc import Iterator, Sequence
from datetime import date
from typing import Annotated, ClassVar, override
from uuid import uuid7

from pydantic import Field
from pydantic_ai.models import Model

from benchmark.judging import Case, Data, Ended, Verdict
from jess.agents.prompts import prompt
from jess.agents.structured import structured
from jess.commands.captures.interpreting import Known, Named
from jess.commands.going_through.cutting import Passage, numbered
from jess.commands.going_through.knowing import there_told
from jess.commands.going_through.places import Place
from jess.commands.going_through.steps import Kind, Kinds, Matches, Split, missing, unmatched
from jess.commands.going_through.topics import MATCH, SORT, SPLIT, Topic, placed, topics_told
from jess.commands.sources.passages import passages
from jess.outside.markers import marked, new_mark


class Part(Data):
    """An email or a page. `label`: as Jess writes it, "Email 1, 2027-01-04"."""

    label: str
    text: str


class ExpectedTopic(Data):
    """Only the fields given are compared, beside the kind."""

    # Words of a sentence it is about
    says: str
    kind: frozenset[Kind]
    # By their short names, as the lists of the case give them; null: nothing there fits
    same_as: str | None = None
    project: str | None = None
    due: date | None = None

    def differs(self, topic: Topic) -> Iterator[str]:
        if topic.kind.kind not in self.kind:
            yield f"kind {topic.kind.kind}"
        found = {"same_as": topic.match.same_as, "project": topic.match.project, "due": topic.kind.due}
        yield from (name for name in sorted(self.model_fields_set & found.keys()) if getattr(self, name) != found[name])


class SourceCase(Case):
    written_tokens: ClassVar[int] = 1_200
    today: date
    parts: Annotated[tuple[Part, ...], Field(min_length=1)]
    # What the user has, by short names: I1, P1, H1
    tasks: Annotated[dict[str, str], Field(default_factory=dict)]
    projects: Annotated[dict[str, str], Field(default_factory=dict)]
    people: Annotated[dict[str, str], Field(default_factory=dict)]
    expects: tuple[ExpectedTopic, ...]

    @override
    async def run(self, model: Model) -> Verdict:
        cut = passages([(each.label, each.text) for each in self.parts])
        passed = numbered(Passage(each.label, each.start, each.end, each.text) for each in cut)
        mark, units = new_mark(), [said for each in passed for said in each.sentences]
        shown = [marked(each.numbered, mark) for each in passed]
        now = (
            f"Today is {self.today:%A} {self.today.isoformat()}, Europe/Brussels. The user's language: {self.language}."
        )
        split = await structured(model, prompt(SPLIT, "Jess"), [now, *shown], Split, lambda _: None)
        found = placed(split, units)
        if len(found) < len(split.topics):
            return Verdict(Ended.WRONG, "an excerpt that isn't in the text")
        if not found:
            return self.judge([], units)
        listed, numbers = topics_told(found, mark), range(len(found))
        kinds = await structured(
            model,
            prompt(SORT, "Jess"),
            [f"{now}\n\n{listed}", *shown],
            Kinds,
            lambda said: missing([each.number for each in said.topics], numbers),
        )
        known, people = Known(projects=_named(self.projects), items=_named(self.tasks)), _named(self.people)
        matches = await structured(
            model,
            prompt(MATCH, "Jess"),
            [f"{listed}\n\n{there_told(known, people, {})}", *shown],
            Matches,
            lambda said: unmatched(said, numbers, known, people),
        )
        kind_of, match_of = {each.number: each for each in kinds.topics}, {each.number: each for each in matches.topics}
        return self.judge([Topic(place, kind_of[at], match_of[at]) for at, (_, place) in enumerate(found)], units)

    def judge(self, topics: Sequence[Topic], units: Sequence[str]) -> Verdict:
        wrong, left = list[str](), list(topics)
        for each in self.expects:
            about = [topic for topic in left if _says(topic.place, units, each.says)]
            if not about:
                wrong.append(f'nothing about "{each.says}"')
                continue
            topic = min(about, key=lambda one: len(list(each.differs(one))))
            left.remove(topic)
            wrong += [f'{field} of "{each.says}"' for field in each.differs(topic)]
        # More of what asks for nothing does no harm
        wrong += [f'"{each.kind.title}", which nobody said' for each in left if each.kind.kind in _ASKS]
        return Verdict(Ended.WRONG, ", ".join(wrong)) if wrong else Verdict(Ended.PASSED)


_ASKS = frozenset({Kind.YOUR_TASK, Kind.YOU_PROMISED, Kind.THEY_PROMISED})


def _named(there: dict[str, str]) -> dict[str, Named]:
    return {ref: Named(uuid7(), name) for ref, name in there.items()}


def _says(place: Place, units: Sequence[str], words: str) -> bool:
    return words in " ".join(" ".join(units[place.first : place.last + 1]).split())
