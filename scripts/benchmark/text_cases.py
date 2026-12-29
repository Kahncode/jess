"""The cases judged by their words: what Jess answers in the chat, and the emails it writes in the user's name."""

import re
from collections.abc import Iterator
from datetime import date
from typing import Annotated, ClassVar, override

from pydantic import Field, model_validator
from pydantic_ai import Agent
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.models import Model

from benchmark.judging import Case, Data, Phrase, Verdict, has, plain, says, verdict_of
from jess.agents.loop import checked
from jess.agents.prompts import prompt
from jess.agents.structured import streamed
from jess.ai.failures import InvalidOutputError
from jess.commands.mail_follow_ups.chasing import say_again
from jess.commands.mail_replies.drafting import Written, written
from jess.outside.markers import marked, new_mark

_ASSISTANT = "Jess"
_MARKER = re.compile(r"\{\{.*?\}\}", re.DOTALL)
# A date or a time the app can't show as you read them: 16:30, 16h30, 2027-01-07, 7/1
_BARE = re.compile(r"\b\d{1,2}[:h]\d{2}\b|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}\b")


def has_bare_date(text: str) -> bool:
    return _BARE.search(_MARKER.sub("…", text)) is not None


class Worded(Case):
    most_words: Annotated[int, Field(gt=0)]
    # Each must be in it, or one of each list
    says: tuple[Phrase, ...] = ()
    # Beside those of the whole file
    never: tuple[str, ...] = ()

    def broken(self, text: str) -> Iterator[str]:
        # A marker is one word
        if (words := len(_MARKER.sub("…", text).split())) > self.most_words:
            yield f"{words} words, over {self.most_words}"
        yield from (f'says "{each}"' for each in self.never if has(text, each))
        for wanted in self.says:
            if not says(text, wanted):
                yield f'doesn\'t say "{wanted if isinstance(wanted, str) else wanted[0]}"'


class TextCase(Worded):
    written_tokens: ClassVar[int] = 150
    # What is true now, as Jess gives it before the user's words
    before: tuple[str, ...] = ()
    said: str

    @override
    async def run(self, model: Model) -> Verdict:
        instructions = prompt("chat", _ASSISTANT)
        agent = Agent(model, output_type=str, instructions=instructions, retries={"output": 1})
        agent.output_validator(checked)
        try:
            text = (await agent.run([*self.before, self.said], event_stream_handler=streamed)).output
        except UnexpectedModelBehavior:
            raise InvalidOutputError from None
        return self.judge(text)

    def judge(self, text: str) -> Verdict:
        broken = list(self.broken(plain(text)))
        if has_bare_date(text):
            broken.append("a date or a time without its marker")
        return verdict_of(broken)


class Received(Data):
    """An email of the thread, the oldest first."""

    sent_on: date
    text: str
    subject: str
    # Whether the user wrote it
    yours: bool = False


class DraftingCase(Worded):
    """An email in the user's name, asked as `jess.commands.mail_replies.writing` asks for it."""

    written_tokens: ClassVar[int] = 200
    today: date
    to: Annotated[tuple[str, ...], Field(min_length=1)]
    # None: a new email
    emails: tuple[Received, ...] = ()
    known: str = ""
    # What the user wants said. None: the answer that follows from the last email
    said: str | None = None
    # Nobody answered the user's own email: what they still wait for, if anything says it. It takes the place of `said`
    asks_again: tuple[str, ...] | None = None
    # Whether the answer is for everyone the email was addressed to; None: not compared
    to_everyone: bool | None = None

    @model_validator(mode="after")
    def _about_something(self) -> DraftingCase:
        if not self.emails and self.said is None:
            msg = "A new email says what the user wants said"
            raise ValueError(msg)
        if self.asks_again is not None and (self.said is not None or not self.emails or not self.emails[-1].yours):
            msg = "What asks again follows an email of the user's, and says nothing else"
            raise ValueError(msg)
        return self

    @override
    async def run(self, model: Model) -> Verdict:
        return self.judge(await written(model, prompt("write-mail", _ASSISTANT), self.told(), self.language))

    def told(self) -> tuple[str, ...]:
        mark = new_mark()
        emails = [
            f"From {'the user' if each.yours else 'them'}, {each.sent_on}:\n"
            + marked(f"{each.subject}\n\n{each.text}", mark)
            for each in self.emails
        ]
        asked = self.said or "Nothing: the last email calls for an answer"
        if self.asks_again is not None:
            asked = say_again(self.asks_again, in_thread=True)
        return (
            f"Today is {self.today:%A %Y-%m-%d}.",
            f"It goes to: {', '.join(self.to)}",
            "\n\n".join(("The emails, the oldest first. Answer the last one.", *emails)) if emails else "",
            f"What is known:\n{self.known}" if self.known else "",
            f"What the user wants said:\n{asked}",
            "" if self.emails else f"Write it in the language `{self.language}`.",
        )

    def judge(self, answer: Written) -> Verdict:
        broken = list(self.broken(plain(answer.text)))
        if not self.emails and not answer.subject:
            broken.append("a new email without a subject")
        if self.to_everyone is not None and answer.to_everyone is not self.to_everyone:
            broken.append("to everyone" if answer.to_everyone else "not to everyone")
        return verdict_of(broken)
