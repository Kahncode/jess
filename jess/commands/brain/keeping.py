"""
A fact a run learned, kept once, on the page of who or what it is about (features §16, D136).

One way for the tool and for a chat about to be shortened. How sure Jess is of it is set here, never by the model: you
said it when your words are found in the chat; else it was worked out, or, once the run read someone else's words, it is
their claim.
"""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.facts import FactFrom, FactText, RememberFact, SaidWords
from jess.commands.brain.in_runs import RunAtWork, Said, find_said, plain
from jess.commands.brain.known import Confidence, Fact
from jess.commands.brain.loaded import pages_now
from jess.commands.brain.named import without_page
from jess.commands.brain.pages import CreatePage, SeveralPeopleError
from jess.commands.brain.paths import (
    CORE_FACTS,
    FOLDERS,
    NAME_MAX_LENGTH,
    BadPathError,
    PageKind,
    folder_of,
    kind_of,
    new_path,
    resolve,
)
from jess.commands.layer import Actor, execute
from jess.commands.people.persons import StartPage
from jess.commands.people.views import at_page, page_of_person
from jess.db.people_models import Person

# Whose claim it is when the run doesn't say
_SOMEONE = "something I read"
# What may stand around a word without changing what it says. Any other sign does: "€500", "C#", "-5", ".5"
_BEFORE_WORDS = "\"'«»(["
_AFTER_WORDS = "\"'«»)].,;:!?"
# As a fact's text
_LONGEST = 1_000


class NewFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # `core`: the core facts, about the user, which every conversation needs
    kind: PageKind
    # Of who or what it is about, "Marta Lind"; for the core facts, anything
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX_LENGTH + 20)]
    text: FactText
    # A person's id, when several have this name
    person_id: UUID | None = None
    # The user's own words that say it, copied from their message. Null: they didn't say it
    said: SaidWords | None = None
    # What it was worked out from, "4 invoices", or who claims it, "an email from Marta"
    source: FactFrom | None = None


@dataclass(frozen=True)
class Kept:
    path: str
    confidence: Confidence
    # False: the page said it already
    new: bool


@dataclass(frozen=True)
class HowKnown:
    text: str
    confidence: Confidence
    source: str | None


async def said_in(session: AsyncSession, run: RunAtWork, words: str | None) -> Said | None:
    return None if words is None else await find_said(session, run, words)


def how_known(run: RunAtWork, text: str, said: Said | None, source: str | None) -> HowKnown:
    if said is not None and (whole := said.sentences) and (not run.tainted or len(whole) <= _LONGEST):
        # After someone else's words, yours are kept as you wrote them
        return HowKnown(whole if run.tainted else text, Confidence.STATED, None)
    if run.tainted:
        return HowKnown(text, Confidence.CLAIMED, source or _SOMEONE)
    return HowKnown(text, Confidence.INFERRED, source)


async def keep_fact(session: AsyncSession, run: RunAtWork, new: NewFact) -> Kept:
    """On its page, made when there is none. The core facts of a run that read someone else's words are refused."""
    pages = await pages_now(session)
    path = await _path_of(session, new, pages.content)
    known = how_known(run, new.text, await said_in(session, run, new.said), new.source)
    if path is None:
        path, pages = await _new_page(session, new), await pages_now(session)
    there = _alike(known.text, new.name, pages.page(path).facts)
    text = known.text
    if there is not None:
        if there.known.confidence.strength >= known.confidence.strength:
            return Kept(path, there.known.confidence, new=False)
        # Said better now: the line that is there takes it, but for words that must stay exactly yours
        text = text if run.tainted else there.text
    fact = RememberFact(path=path, text=text, confidence=known.confidence, source=known.source, said=new.said)
    done = await execute(session, fact, actor=Actor.JESS)
    return Kept(path, known.confidence, new=done.change_set_id is not None)


async def _path_of(session: AsyncSession, new: NewFact, pages: Collection[str]) -> str | None:
    """None: there is no page yet. Refused, before anything is written, when several people have the name."""
    if new.kind is PageKind.CORE:
        return CORE_FACTS
    if new.kind is PageKind.PERSON and new.person_id is not None:
        return await page_of_person(session, new.person_id)
    path = page_named(new.kind, new.name, pages)
    if new.kind is PageKind.PERSON and new.name not in pages:
        people = await without_page(session, new.name)
        if people and path is not None and kind_of(path) is PageKind.PERSON:
            people.append(await at_page(session, Person, path))
        if len(people) > 1:
            raise SeveralPeopleError(new.name, people)
    return path


async def _new_page(session: AsyncSession, new: NewFact) -> str:
    if new.kind is PageKind.PERSON and new.person_id is not None:
        return (await execute(session, StartPage(person_id=new.person_id), actor=Actor.JESS)).value.path
    return (await execute(session, CreatePage(kind=new.kind, name=new.name), actor=Actor.JESS)).value.path


def names_core_facts(name: str) -> bool:
    return resolve(name, "", (CORE_FACTS,)) is not None


def page_named(kind: PageKind, name: str, pages: Collection[str]) -> str | None:
    """
    The page there is, in its kind's folder or one you made. None: a new one, whose name is checked.

    Never the core facts, which only their own kind writes.
    """
    if (path := name if name in pages else resolve(name, new_path(kind, "x"), pages)) is None:
        new_path(kind, name)
        return None
    if path == CORE_FACTS:
        raise BadPathError(name)
    # A project and a person may share a name
    others = {folder for each, folder in FOLDERS.items() if each is not kind}
    return None if name not in pages and folder_of(path) in others else path


def _alike(text: str, name: str, facts: list[Fact]) -> Fact | None:
    """The fact that says the same but for the name of its page, capitals and the punctuation around words: "Marta prefers email"."""
    of = set(_words(name))

    def bare(said: str) -> list[str]:
        return [word for word in _words(said) if word not in of]

    wanted = bare(text)
    return next((fact for fact in facts if wanted and bare(fact.text) == wanted), None)


def _words(text: str) -> list[str]:
    words = (word.lstrip(_BEFORE_WORDS).rstrip(_AFTER_WORDS) for word in plain(text).split())
    return [word for word in words if word]
