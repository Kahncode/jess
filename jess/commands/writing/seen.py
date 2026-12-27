"""What the run that reads your sent emails says of how you write, and what of it is kept (tech §4.2, D145)."""

from collections.abc import Mapping, Sequence
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.writing.facts import Letters
from jess.commands.writing.page import EVERYWHERE_NAME

_Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1_200, pattern=r"^[^\x00]*$")]
_Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\x00\n]*$")]


class SeenPart(BaseModel):
    """How you write somewhere, as your emails show it: a proposal, which the interview asks you about."""

    # Of the page, when there is one of this name already
    name: str
    # The account they were sent from. None: they are of several
    connection_id: UUID | None = None
    audience: str = ""
    text: str


class _Place(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: _Name
    # The account it is about, as it was given: "A1". Null: several
    account: str | None = None
    # Who they are written to, in a word or two: "clients"
    audience: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60, pattern=r"^[^\x00\n]*$")] = ""
    text: _Text


class HabitsRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    everywhere: _Text
    places: Annotated[list[_Place], Field(max_length=8)] = []


class Checking:
    """
    What is wrong with an answer, for the model, and what is kept of it.

    One that repeats something of the emails is asked again, once. What still does then is left out line by line, so
    nothing that code can tell reaches what is kept.
    """

    def __init__(self, letters: Letters, accounts: Mapping[str, UUID]) -> None:
        self._letters, self._accounts = letters, accounts
        self._asked_again = False

    def problem(self, said: HabitsRead) -> str | None:
        if unknown := {each.account for each in said.places} - {None, *self._accounts}:
            return f"No account {', '.join(sorted(map(str, unknown)))} was given"
        texts = [said.everywhere, *(text for each in said.places for text in (each.name, each.audience, each.text))]
        repeated = [each for text in texts for each in self._letters.repeats(text)]
        if not repeated or self._asked_again:
            return None
        self._asked_again = True
        return f"Say how they write, never what about: leave out {'; '.join(dict.fromkeys(repeated[:20]))}"

    def kept(self, said: HabitsRead) -> list[SeenPart]:
        clean, found = self._letters.without_private, list[SeenPart]()
        if everywhere := clean(said.everywhere):
            found.append(SeenPart(name=EVERYWHERE_NAME, text=everywhere))
        for each in said.places:
            if (name := clean(each.name)) and (text := clean(each.text)):
                account = self._accounts[each.account] if each.account else None
                found.append(SeenPart(name=name, connection_id=account, audience=clean(each.audience), text=text))
        return found


def told(emails: Sequence[tuple[str, str, str, str]], names: Sequence[str]) -> str:
    """Each with its account, its reader and its language. Readers are numbers: who they are is no matter."""
    parts = ", ".join(f'"{each}"' for each in names) or "none yet"
    texts = [
        f"Email {number}, from account {account}, to {reader}, language {language or 'unknown'}:\n{text}"
        for number, (account, reader, language, text) in enumerate(emails, start=1)
    ]
    return "\n\n".join([f"Parts the page has: {parts}", *texts])
