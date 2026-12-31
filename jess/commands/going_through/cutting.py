"""A source's passages, cut again by its topics, and what code proposes of each (tech §2.9): pure, with no model."""

import hashlib
import uuid
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from jess.commands.captures.reading import Reading, Said
from jess.commands.going_through.knowing import Beside
from jess.commands.going_through.places import Piece, Span, pieces, sentences
from jess.commands.going_through.proposing import NewSegment
from jess.commands.going_through.steps import KindSaid, MatchSaid, reading_of
from jess.commands.going_through.topics import Passed, Topic
from jess.commands.sources.views import SourceKind
from jess.db.source_models import SourceRow

# What one call reads, in characters
_AT_ONCE = 40_000


@dataclass(frozen=True)
class Passage:
    """Of a document, with its row's id; of one only linked, with the email, the file or the notes it is in."""

    label: str
    start: int
    end: int
    text: str
    id: UUID | None = None
    part: str | None = None

    def whole(self) -> NewSegment:
        """As it was, about nothing yet."""
        return NewSegment(id=self.id or uuid.uuid7(), label=self.label, start=self.start, end=self.end, text=self.text)


@dataclass
class Cut:
    segments: list[NewSegment] = field(default_factory=list)
    readings: list[Reading] = field(default_factory=list)
    # The words of each segment as a tool will quote them
    texts: list[str] = field(default_factory=list)


def chunks(passages: Iterable[Passage]) -> Iterator[list[Passage]]:
    some: list[Passage] = []
    for each in passages:
        if some and sum(len(one.text) for one in some) + len(each.text) > _AT_ONCE:
            yield some
            some = []
        some.append(each)
    if some:
        yield some


def numbered(passages: Iterable[Passage]) -> list[Passed]:
    """As a model reads them: each sentence with its number."""
    found, first = [], 0
    for each in passages:
        said = tuple(each.text[span.start : span.end] for span in sentences(each.text))
        found.append(Passed(each.label, first, said, each.text))
        first += len(said)
    return found


def digest_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def cut(source: SourceRow, passages: Sequence[Passage], topics: Sequence[Topic], beside: Beside) -> Cut:
    """`passages`: those of one call, whose sentences are numbered from 0."""
    done, places = Cut(), [(at, each.place) for at, each in enumerate(topics)]
    linked, in_segment = source.storage == "reference", dict[int, UUID]()
    for passed, passage in zip(numbered(passages), passages, strict=True):
        spans = sentences(passage.text)
        found = pieces(range(passed.first, passed.first + len(spans)), places)
        for each in found:
            span = Span(spans[each.first - passed.first].start, spans[each.last - passed.first].end)
            shown = [at for at in sorted(each.topics) if each.first <= topics[at].place.at <= each.last]
            if linked and not each.topics:
                continue
            segment, text = passage.whole(), passage.text[span.start : span.end]
            if len(found) > 1:
                where = {"start": passage.start + span.start, "end": passage.start + span.end}
                segment = segment.model_copy(update={"id": uuid.uuid7(), "text": text, **where})
            if linked:
                excerpts = "\n".join(topics[at].place.excerpt for at in shown)
                kept = {"part": passage.part, "digest": digest_of(text), "text": excerpts}
                segment = segment.model_copy(update=kept)
            done.segments.append(segment.model_copy(update=_about(each, topics, beside)))
            done.texts.append(text)
            in_segment |= dict.fromkeys(shown, segment.id)
    done.readings = [_reading(source, each, beside, in_segment[at]) for at, each in enumerate(topics)]
    return done


def _about(piece: Piece, topics: Sequence[Topic], beside: Beside) -> dict[str, object]:
    """Whose it is, when it is about one topic. A sentence about two belongs to neither: it goes to nobody unasked."""
    if len(piece.topics) != 1:
        return {}
    topic = topics[next(iter(piece.topics))]
    same_as = beside.known.items[topic.match.same_as].id if topic.match.same_as else None
    project_id = beside.known.projects[topic.match.project].id if topic.match.project else None
    return {
        "summary": topic.kind.title,
        "kind": topic.kind.kind,
        # That of the task it is about, whatever the model says
        "project_id": project_id if same_as is None else beside.project_of.get(same_as),
        "person_id": _person(topic.match, beside),
    }


def _person(match: MatchSaid, beside: Beside) -> UUID | None:
    return beside.people[match.person].id if match.person else None


def _reading(source: SourceRow, topic: Topic, beside: Beside, segment_id: UUID) -> Reading:
    said = Said(segment_id=segment_id, by=_by(source, topic.kind))
    who, excerpt = _person(topic.match, beside), topic.place.excerpt
    return reading_of(topic.kind, topic.match, beside.known, person_id=who, said=said, excerpt=excerpt)


def _by(source: SourceRow, kind: KindSaid) -> str:
    where = {SourceKind.THREAD: "the emails", SourceKind.MEETING: "the notes of"}.get(
        SourceKind(source.kind), "the file"
    )
    return " ".join(f"{kind.who or 'Someone'}, in {where} {source.name}".split())[:300]
