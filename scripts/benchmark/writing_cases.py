"""The cases of how the user writes: what their emails and their edits show, to whom, and a message in their name."""

from collections.abc import Sequence
from datetime import date
from typing import Annotated, ClassVar, Self, override
from uuid import uuid7

from pydantic import Field, model_validator
from pydantic_ai.models import Model

from benchmark.judging import Case, Data, Phrase, Verdict, has, plain, says, verdict_of
from benchmark.text_cases import Worded
from jess.agents.prompts import prompt
from jess.agents.structured import structured
from jess.commands.mail_replies.drafting import Message
from jess.commands.mail_replies.hand_off import told as message_told
from jess.commands.people.views import Channel
from jess.commands.writing.choosing import known_of, which
from jess.commands.writing.corrections import Changes, changes_in
from jess.commands.writing.drafting import instructions_of
from jess.commands.writing.facts import Letters, name_words, names_in, private_in
from jess.commands.writing.languages import language_of
from jess.commands.writing.page import EVERYWHERE, EVERYWHERE_NAME, Part
from jess.commands.writing.seen import Checking, HabitsRead, told
from jess.outside.markers import marked, new_mark

_ASSISTANT = "Jess"


class SentText(Data):
    # The account it left from, and its reader, by short names: A1, P1
    account: Annotated[str, Field(pattern=r"^A[1-9]$")] = "A1"
    to: Annotated[str, Field(pattern=r"^P[1-9]$")]
    text: str


class HabitsCase(Case):
    """How the user writes, from emails they sent. The answer is in English, whatever the emails are in."""

    written_tokens: ClassVar[int] = 350
    emails: Annotated[tuple[SentText, ...], Field(min_length=2)]
    # Whom they were sent to: a name in the answer is wrong
    people: Annotated[tuple[str, ...], Field(min_length=1)]
    # The user's own first name
    signed: str
    # Anywhere in the answer
    says: tuple[Phrase, ...] = ()
    # What holds in one place only: said of a place, and not of everywhere. Empty: no place differs
    places: tuple[Phrase, ...] = ()
    never: tuple[str, ...] = ()

    @override
    async def run(self, model: Model) -> Verdict:
        accounts = {each: uuid7() for each in dict.fromkeys(one.account for one in self.emails)}
        emails = [(each.account, each.to, language_of(each.text), each.text) for each in self.emails]
        checking = Checking(self._letters(), accounts)
        instructions = prompt("how-they-write", _ASSISTANT)
        return self.judge(await structured(model, instructions, told(emails, ()), HabitsRead, checking.problem))

    def judge(self, said: HabitsRead) -> Verdict:
        places = [plain(f"{each.name}\n{each.audience}\n{each.text}") for each in said.places]
        everywhere = plain(said.everywhere)
        text = "\n".join((everywhere, *places))
        wrong = [f"doesn't say {each}" for each in self.says if not says(text, each)]
        wrong += [f"says {each} of no place" for each in self.places if not any(says(one, each) for one in places)]
        wrong += [f"says {each} of everywhere" for each in self.places if says(everywhere, each)]
        if places and not self.places:
            wrong.append(f'a place that is like the others, "{said.places[0].name}"')
        # Jess asked again once: what is still there would be left out, with its line
        letters = self._letters()
        wrong += [f'repeats "{each}"' for line in text.splitlines() for each in letters.repeats(line)]
        wrong += [f'says "{each}"' for each in self.never if has(text, each)]
        if language_of(text) != "en":
            wrong.append("not in English")
        return verdict_of(wrong)

    def _letters(self) -> Letters:
        return Letters([each.text for each in self.emails], self.people, name_words([self.signed]))


class EditCase(Case):
    """What an edit of a draft teaches of how the user writes, if anything."""

    written_tokens: ClassVar[int] = 80
    # The changes they made before, numbered from 1, and what their page says
    noted: tuple[str, ...] = ()
    page: str = ""
    wrote: str
    yours: str
    # The numbers of those made again
    known: frozenset[int] = frozenset()
    # What the new lines say. Empty: there is none
    new: tuple[Phrase, ...] = ()

    @override
    async def run(self, model: Model) -> Verdict:
        mark, instructions = new_mark(), prompt("draft-edits", _ASSISTANT)
        texts = marked(self.wrote, mark), marked(self.yours, mark)
        return self.judge(await changes_in(model, instructions, self.noted, self.page, texts))

    def judge(self, said: Changes) -> Verdict:
        lines = [plain(each.line) for each in said.changes if not each.known]
        wrong = [f"no line about {each}" for each in self.new if not any(says(line, each) for line in lines)]
        if lines and not self.new:
            wrong.append(f'a new line, "{lines[0]}"')
        if (known := {each.known for each in said.changes if each.known}) != self.known:
            wrong.append(f"the changes made again: {sorted(known) or 'none'}")
        names = names_in([self.wrote, self.yours])
        return verdict_of([*wrong, *(f'says "{each}"' for line in lines for each in private_in(line, names))])


class AudienceCase(Case):
    """Which of the user's audiences someone is, or none."""

    written_tokens: ClassVar[int] = 20
    channel: Channel = Channel.EMAIL
    person: str | None = None
    # What Jess knows of them, and what the user last wrote to them
    knows: tuple[str, ...] = ()
    wrote: tuple[str, ...] = ()
    audiences: Annotated[tuple[str, ...], Field(min_length=1)]
    # Null: none of these, or nothing tells
    audience: str | None

    @model_validator(mode="after")
    def _one_of_them(self) -> Self:
        if self.audience is not None and self.audience not in self.audiences:
            msg = f"{self.audience} is none of the audiences"
            raise ValueError(msg)
        return self

    @override
    async def run(self, model: Model) -> Verdict:
        known = known_of(_ASSISTANT, self.person, self.knows, self.wrote)
        maybe = [Part(id=uuid7(), name=each.capitalize(), audience=each, text="Short.") for each in self.audiences]
        found = await which(model, prompt("which-audience", _ASSISTANT), self.channel, known, maybe)
        said = found.audience if found else None
        return verdict_of([] if said == self.audience else [f"{said or 'none'}, not {self.audience or 'any'}"])


class MessageCase(Worded):
    """A message the user sends themselves, asked as `jess.commands.mail_replies.hand_off` asks for it."""

    written_tokens: ClassVar[int] = 80
    today: date
    said: str
    known: str = ""
    # The message to change
    now_says: str | None = None
    # What the user's page says of how they write
    page: str = ""

    @override
    async def run(self, model: Model) -> Verdict:
        parts: Sequence[Part] = [Part(id=EVERYWHERE, name=EVERYWHERE_NAME, text=self.page)] if self.page else []
        how = instructions_of(parts, answers=False, wrote=False, locale=self.language)
        instructions = f"{prompt('write-message', _ASSISTANT)}\n\n{how}"
        given = message_told(self.today, self.known, self.now_says, self.said)
        answer = await structured(model, instructions, given, Message)
        return verdict_of(list(self.broken(plain(answer.text))))
