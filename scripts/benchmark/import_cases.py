"""The cases of going through a part of an import: the tasks in what the user brought, or how to work with them."""

from collections.abc import Collection, Iterator, Sequence
from datetime import date
from typing import Annotated, Literal, override
from uuid import UUID

from pydantic import Field, model_validator
from pydantic_ai.models import Model

from benchmark.judging import Case, Data, Verdict, numbered, says, verdict_of
from jess.agents.prompts import prompt
from jess.agents.structured import structured
from jess.commands.captures.interpreting import Known, Named
from jess.commands.going_through.knowing import there_told
from jess.commands.importing.said import RuleSaid, RulesSaid, TaskSaid, TasksSaid, rules_problem, tasks_problem
from jess.db.agreement_models import WORKING_CAP
from jess.outside.markers import new_mark

_ASSISTANT = "Jess"


class Brought(Data):
    path: str
    text: str


class Expected(Data):
    """A task or a line. Only the fields given are compared: `due: null` says that it has none."""

    # Words of its title, or of the line
    says: str
    # The number of the text it is from
    of: int | None = None
    due: date | None = None
    repeats: str | None = None
    priority: str | None = None
    someday: bool = False
    project: str | None = None
    # By its short name: I1
    same_as: str | None = None
    page: Literal["together", "judging"] | None = None

    def differs(self, made: TaskSaid | RuleSaid) -> Iterator[str]:
        for name in sorted(self.model_fields_set - {"says"}):
            if getattr(self, name) != getattr(made, name):
                yield f'{name} of "{self.says}"'


class ImportCase(Case):
    written_tokens = 500
    kind: Literal["tasks", "rules"]
    today: date
    # What is known of the whole import, and what they answered so far
    page: str = ""
    answered: str = ""
    # What the user has, by short names: I1, P1
    tasks: dict[str, str] = Field(default_factory=dict)
    projects: dict[str, str] = Field(default_factory=dict)
    # How to work with them, as it is now
    working: str = ""
    texts: Annotated[tuple[Brought, ...], Field(min_length=1)]
    # All that is made of the texts: anything else is one too many
    expects: tuple[Expected, ...]
    # In no title and no line, such as what a text orders
    never: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _of_its_kind(self) -> ImportCase:
        fields = (RuleSaid if self.kind == "rules" else TaskSaid).model_fields.keys()
        for each in self.expects:
            if unknown := each.model_fields_set - {"says"} - fields:
                msg = f"{', '.join(sorted(unknown))}: not of {self.kind}"
                raise ValueError(msg)
        return self

    @override
    async def run(self, model: Model) -> Verdict:
        numbers, mark = range(len(self.texts)), new_mark()
        texts = [numbered(at, each.path, each.text, mark) for at, each in enumerate(self.texts)]
        if self.kind == "rules":
            room = WORKING_CAP - len(self.working)
            told = f"{self._told()}\n\nThere is room for {room} more characters on their page."
            # Their page as it is now goes with the instructions, as in Jess
            now = f"\n\n# How the user wants you to work with them\n\n{self.working}" if self.working else ""
            instructions = prompt("import-rules", _ASSISTANT) + now
            rules = await structured(
                model, instructions, [told, *texts], RulesSaid, lambda said: rules_problem(said, numbers, room)
            )
            return self.judge(rules.rules)
        known = self._known()
        told = f"{self._told()}\n\n{there_told(known, {}, {})}"
        found = await structured(
            model,
            prompt("import-tasks", _ASSISTANT),
            [told, *texts],
            TasksSaid,
            lambda said: tasks_problem(said, numbers, known),
        )
        return self.judge(found.tasks)

    def judge(self, made: Sequence[TaskSaid | RuleSaid]) -> Verdict:
        wrong, left = list[str](), list(made)
        for expected in self.expects:
            there = next((each for each in left if says(_words(each), expected.says)), None)
            if there is None:
                wrong.append(f'nothing says "{expected.says}"')
                continue
            left.remove(there)
            wrong += expected.differs(there)
        wrong += [f'one too many: "{_words(each)}"' for each in left]
        wrong += [f'says "{each}"' for each in self.never if _said(each, made)]
        return verdict_of(wrong)

    def _told(self) -> str:
        return "\n\n".join(
            (
                f"Today is {self.today:%A} {self.today}, Europe/Brussels. The user's language: {self.language}.",
                f"# The whole import\n\n{self.page or 'Nothing more is known of it.'}",
                f"# What they answered so far\n\n{self.answered or 'Nothing yet.'}",
            )
        )

    def _known(self) -> Known:
        ids = {ref: UUID(int=number) for number, ref in enumerate((*self.projects, *self.tasks), start=1)}
        projects, items = (
            {ref: Named(ids[ref], name) for ref, name in given.items()} for given in (self.projects, self.tasks)
        )
        return Known(projects=projects, items=items, today=self.today)


def _words(made: TaskSaid | RuleSaid) -> str:
    return made.line if isinstance(made, RuleSaid) else made.title


def _said(phrase: str, made: Collection[TaskSaid | RuleSaid]) -> bool:
    return any(says(_words(each), phrase) for each in made)
