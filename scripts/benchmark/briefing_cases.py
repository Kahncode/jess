"""The cases of a routine's first lines: worded from its rows, and nothing in them that the rows don't say."""

import re
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, ClassVar, override

from pydantic import Field
from pydantic_ai.models import Model

from benchmark.judging import Verdict, plain, verdict_of
from benchmark.text_cases import Worded, has_bare_date
from jess.agents.markers import broken_markers
from jess.agents.prompts import prompt
from jess.commands.routines.facts import PartToWord, RowsToWord, made_up
from jess.commands.routines.kinds import PartRow
from jess.commands.routines.word_run import Worded as FirstLines
from jess.commands.routines.word_run import first_lines
from jess.commands.writing.languages import language_of
from jess.outside.markers import marked, new_mark

_ASSISTANT = "Jess"
_MARKER = re.compile(r"\{\{.*?\}\}", re.DOTALL)
_WORD = re.compile(r"[^\W\d_]+")
# What comes before the first word of a sentence, or of what follows a colon
_STARTS = re.compile(r"(?:^|[.!?:\n])\W*$")
_CALENDAR = """
monday tuesday wednesday thursday friday saturday sunday
january february march april may june july august september october november december
lundi mardi mercredi jeudi vendredi samedi dimanche
janvier février mars avril mai juin juillet août septembre octobre novembre décembre
lunes martes miércoles jueves viernes sábado domingo
enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre
"""
_DAYS_AND_MONTHS = frozenset(_CALENDAR.split())


class BriefingCase(Worded):
    """A routine's first lines, asked as `jess.commands.routines.word_run` asks for them."""

    written_tokens: ClassVar[int] = 120
    routine: str
    # Where the user is, without a zone, as every time of the rows
    now: datetime
    parts: Annotated[tuple[PartToWord, ...], Field(min_length=1)]

    @override
    async def run(self, model: Model) -> Verdict:
        mark = new_mark()
        shown = [PartToWord(part=each.part, rows=[_shown(row, mark) for row in each.rows]) for each in self.parts]
        told = RowsToWord(routine=self.routine, now=self.now, parts=shown)
        return self.judge(await first_lines(model, prompt("routine-lines", _ASSISTANT), told))

    def judge(self, answer: FirstLines) -> Verdict:
        text = plain("\n".join(answer.lines))
        wrong = list(self.broken(text))
        if broken := broken_markers(text):
            wrong += [f"a marker that can't be read, {each}" for each in broken]
        else:
            # Against the rows without their marks, whose ids hold digits
            told = RowsToWord(routine=self.routine, now=self.now, parts=list(self.parts))
            wrong += [f'makes up "{each}"' for each in made_up(text, told)]
        wrong += [f'names "{each}"' for each in self._unknown_names(text)]
        if has_bare_date(text):
            wrong.append("a date or a time without its marker")
        # Few words tell close languages apart badly, such as French and Dutch: only English is told from the others
        said = language_of(_MARKER.sub(" ", text))
        if said and (said == "en") != (self.language == "en"):
            wrong.append(f"not in {self.language}")
        return verdict_of(wrong)

    def _unknown_names(self, text: str) -> Iterator[str]:
        rows = [row for part in self.parts for row in part.rows]
        texts = [self.routine, *(part.part for part in self.parts), *(row.text for row in rows)]
        texts += [row.note for row in rows if row.note]
        known = {word.casefold() for each in texts for word in _WORD.findall(plain(each))} | _DAYS_AND_MONTHS
        said = _MARKER.sub("…", text)
        for found in _WORD.finditer(said):
            word = found[0]
            # A single letter is "I", or what an apostrophe cut off
            if len(word) == 1 or not word[0].isupper() or word.casefold() in known:
                continue
            if not _STARTS.search(said[: found.start()]):
                yield word


def _shown(row: PartRow, mark: str) -> PartRow:
    """As `jess.outside.gate` shows it."""
    if not row.untrusted:
        return row
    note = marked(row.note, mark) if row.note else row.note
    return row.model_copy(update={"text": marked(row.text, mark), "note": note})
