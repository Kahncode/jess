"""Going through an answer, to its words from outside: each with the event, the item, the page or the contact it is in."""

from collections.abc import Callable, Collection
from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from jess.commands.brain.loaded import LinkedPage, LoadedPage
from jess.commands.brain.paths import SUFFIX
from jess.commands.calendars.views import CalendarEventView, CalendarHealth
from jess.commands.coaching.questions import CoachingQuestionView
from jess.commands.decisions.beside import FoundIn
from jess.commands.imports.words import PieceWords
from jess.commands.items.labels import LabelView
from jess.commands.mcp.using import ServiceAnswer
from jess.commands.reviews.goals.next_quarter import SuggestedObjective
from jess.commands.routines.kinds import PartRow
from jess.commands.sources.views import SourceFile, SourcePassage
from jess.outside.sources import DECLARED, Whose, words_of

# What holds words from outside, and its words
type Things = dict[FoundIn, list[str]]
type Each = Callable[[FoundIn, str], str]


def found_in(item_id: UUID | None, title: str | None) -> FoundIn:
    return FoundIn(place="item", id=item_id, name=title)


def rewritten(content: BaseModel, outside: Collection[UUID], *, declared: bool, each: Each) -> dict[str, Any]:
    """As JSON, with `each` text from outside given by the function. `outside`: the items, labels, people and companies whose words are."""
    return _Walk(outside, each, declared=declared).model(content, content.model_dump(mode="json"), None)


class _Walk:
    def __init__(self, outside: Collection[UUID], each: Each, *, declared: bool) -> None:
        self._outside, self._each, self._declared = outside, each, declared

    def model(self, value: BaseModel, dumped: dict[str, Any], part_of: FoundIn | None) -> dict[str, Any]:
        thing, words = self._thing(value, part_of), words_of(type(value))
        given = {}
        for name, kept in dumped.items():
            # One pydantic works out has no annotation here: it counts as words
            has_words = name in words or name not in type(value).model_fields
            given[name] = self._value(getattr(value, name), kept, thing, has_words=has_words)
        return given

    def _thing(self, value: BaseModel, part_of: FoundIn | None) -> FoundIn | None:
        declared = DECLARED.get(type(value)) if self._declared else None
        if declared is None:
            return (part_of or FoundIn(place="tool")) if words_of(type(value)) or not self._declared else part_of
        if declared.whose is Whose.PART:
            return part_of
        if declared.whose is Whose.WEB:
            # Each page by itself: one that seems to give orders doesn't hold back the others
            return FoundIn(place="web", name=getattr(value, "address", None))
        if declared.whose is Whose.OUTSIDE:
            return part_of or FoundIn(place="tool")
        if declared.whose is Whose.ITEM:
            item_id = getattr(value, "item_id", None) or getattr(value, "id", None)
            return found_in(item_id, getattr(value, "title", None)) if item_id in self._outside else None
        if declared.whose is Whose.NAME:
            is_outside = getattr(value, "id", None) in self._outside
        else:
            is_outside = declared.whose is Whose.ROW and getattr(value, "untrusted", True)
        return _row(value) if is_outside else None

    def _value(self, value: Any, dumped: Any, thing: FoundIn | None, *, has_words: bool) -> Any:  # noqa: ANN401 - JSON
        if isinstance(value, BaseModel):
            return self.model(value, dumped, thing)
        if isinstance(value, dict):
            return {
                self._key(key, name, thing): self._value(
                    each, dumped[name], self._of(key, each, thing), has_words=has_words
                )
                for (key, each), name in zip(value.items(), dumped, strict=True)
            }
        if isinstance(value, list | tuple | set | frozenset):
            pairs = zip(value, dumped, strict=True)
            return [self._value(each, kept, thing, has_words=has_words) for each, kept in pairs]
        is_text = isinstance(value, str) and not isinstance(value, Enum)
        if is_text and has_words and thing is not None and value.strip():
            return self._each(thing, value)
        return dumped

    def _of(self, key: object, title: object, thing: FoundIn | None) -> FoundIn | None:
        """Titles by the ids of their items."""
        if not isinstance(key, UUID) or key not in self._outside:
            return thing
        return found_in(key, title if isinstance(title, str) else None)

    def _key(self, key: object, name: str, thing: FoundIn | None) -> str:
        return self._each(thing, name) if isinstance(key, str) and thing is not None else name


def _row(value: BaseModel) -> FoundIn:  # noqa: C901, PLR0911 - one for each type
    if isinstance(value, CalendarEventView):
        starts_at: datetime = value.starts_at
        return FoundIn(place="event", id=value.id, name=value.title or None, who=value.author, at=starts_at)
    if isinstance(value, CalendarHealth):
        return FoundIn(place="calendar", id=value.id, name=value.name or None)
    if isinstance(value, LoadedPage | LinkedPage):
        return FoundIn(place="page", name=value.path.removesuffix(SUFFIX))
    if isinstance(value, SourceFile | SourcePassage):
        # Each passage by itself: one that seems to give orders doesn't hold back the others
        return FoundIn(place="source", id=getattr(value, "passage_id", value.source_id), name=value.name)
    if isinstance(value, PartRow):
        # Each by itself: one that seems to give orders doesn't hold back the others
        place = value.link.to if value.link and value.link.to in {"item", "event"} else "tool"
        return FoundIn.model_validate({"place": place, "name": value.text})
    if isinstance(value, SuggestedObjective):
        return found_in(value.source_id, value.title)
    if isinstance(value, CoachingQuestionView) and value.item:
        return found_in(value.item.id, value.item.title)
    if isinstance(value, PieceWords):
        # Each by itself, as above
        return FoundIn(place="import", id=value.import_id, name=value.path)
    if isinstance(value, ServiceAnswer):
        return FoundIn(place="tool", name=value.service)
    if isinstance(value, LabelView):
        return FoundIn(place="label", id=value.id, name=value.name)
    return FoundIn(place="contact", id=getattr(value, "id", None), name=getattr(value, "name", None))
