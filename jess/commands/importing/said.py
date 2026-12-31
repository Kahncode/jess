"""
What the reader says of the pieces of a part (tech §4.2, §4.8), and what code makes of it.

Code acts on nothing else of it than typed fields: a day, a rule, one of the short names it gave itself. The words are
someone else's, kept as such.
"""

from collections.abc import Collection, Mapping, Sequence
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from jess.commands.captures.interpreting import Known
from jess.commands.captures.reading import Day
from jess.commands.importing.becoming import (
    MOST_THINGS,
    ChangeThings,
    Heading,
    KeptOption,
    NewQuestion,
    NewThing,
    Outcome,
    ProjectName,
    RuleBecomes,
    TaskBecomes,
    Why,
    left_out,
)
from jess.commands.items.common import Body, Priority, Title
from jess.commands.items.labels import LabelName
from jess.commands.mail_sorting.reading import storable
from jess.commands.series.commands import Rule

_Ref = Annotated[str, StringConstraints(max_length=10)]
_Number = Annotated[int, Field(ge=0)]
_TOLD = 20
# More than one card holds: code makes several cards of them
_MOST_SAID = 500


class _Said(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LeftOutSaid(_Said):
    of: _Number
    reason: Why


class TaskLeftOutSaid(LeftOutSaid):
    # What it would be called: the user can take it back
    title: Annotated[Title, BeforeValidator(storable)] | None = None


class ChangeSaid(_Said):
    # The numbers of the tasks it changes, in the order of `tasks`, from 0
    tasks: Annotated[list[_Number], Field(min_length=1, max_length=_MOST_SAID)]
    skip: bool | None = None
    someday: bool | None = None
    project: ProjectName | None = None


class OptionSaid(_Said):
    label: Heading
    changes: Annotated[list[ChangeSaid], Field(max_length=10)] = []


class QuestionSaid(_Said):
    title: Heading
    options: Annotated[list[OptionSaid], Field(min_length=2, max_length=4)]


class TaskSaid(_Said):
    # The number of the text it is in
    of: _Number
    title: Annotated[Title, BeforeValidator(storable)]
    notes: Annotated[Body, BeforeValidator(storable)] = ""
    someday: bool = False
    due: Day | None = None
    repeats: Rule | None = None
    priority: Priority | None = None
    labels: Annotated[list[Annotated[LabelName, BeforeValidator(storable)]], Field(max_length=20)] = []
    project: ProjectName | None = None
    steps: Annotated[list[Annotated[Title, BeforeValidator(storable)]], Field(max_length=50)] = []
    # The short name of the task it is, among those there are
    same_as: _Ref | None = None
    why: Why


class TasksSaid(_Said):
    tasks: Annotated[list[TaskSaid], Field(max_length=_MOST_SAID)]
    left_out: Annotated[list[TaskLeftOutSaid], Field(max_length=MOST_THINGS)] = []
    questions: Annotated[list[QuestionSaid], Field(max_length=3)] = []


class RuleSaid(_Said):
    of: _Number
    page: Literal["together", "judging"]
    line: Annotated[
        str, BeforeValidator(storable), StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    why: Why


class RulesSaid(_Said):
    rules: Annotated[list[RuleSaid], Field(max_length=50)]
    left_out: Annotated[list[LeftOutSaid], Field(max_length=MOST_THINGS)] = []


class PairSaid(_Said):
    number: _Number
    # null: it can't be told
    same: bool | None


class SameSaid(_Said):
    """Whether two titles that are close are one thing to do."""

    pairs: Annotated[list[PairSaid], Field(max_length=300)]


def _unsaid(numbers: Collection[int], said: Collection[int]) -> str | None:
    if wrong := sorted(set(said) - set(numbers)):
        return f"There is no text {', '.join(map(str, wrong[:_TOLD]))}"
    if missing := sorted(set(numbers) - set(said)):
        return f"Say what becomes of each text, or leave it out with a reason: {', '.join(map(str, missing[:_TOLD]))}"
    return None


def tasks_problem(said: TasksSaid, numbers: Collection[int], known: Known) -> str | None:
    if wrong := _unsaid(numbers, [each.of for each in (*said.tasks, *said.left_out)]):
        return wrong
    if unknown := {each.same_as for each in said.tasks if each.same_as} - known.items.keys():
        return f"No task there is has the name {', '.join(sorted(unknown)[:_TOLD])}"
    changed = {n for one in said.questions for option in one.options for change in option.changes for n in change.tasks}
    if beyond := sorted(each for each in changed if each >= len(said.tasks)):
        return f"There is no task {', '.join(map(str, beyond[:_TOLD]))} for an answer to change"
    return None


def rules_problem(said: RulesSaid, numbers: Collection[int], room: int) -> str | None:
    if wrong := _unsaid(numbers, [each.of for each in (*said.rules, *said.left_out)]):
        return wrong
    if (length := sum(len(each.line) + 1 for each in said.rules)) > room:
        return f"These lines have {length} characters, and there is room for {room}: keep those that matter most"
    return None


def pairs_problem(said: SameSaid, count: int) -> str | None:
    return None if {each.number for each in said.pairs} == set(range(count)) else "Answer each pair, once"


def tasks_as_things(
    said: TasksSaid, pieces: Mapping[int, UUID], known: Known
) -> tuple[list[NewThing], list[NewQuestion]]:
    things = [
        NewThing(
            piece_ids=(pieces[each.of],),
            becomes=TaskBecomes(
                **each.model_dump(exclude={"of", "why", "same_as"}),
                same_as=known.items[each.same_as].id if each.same_as else None,
            ),
            why=each.why,
            outcome=Outcome.PROPOSED,
        )
        for each in said.tasks
    ]
    return [*things, *_out(said.left_out, pieces, {each.of for each in said.tasks})], [
        NewQuestion(title=each.title, options=tuple(_option(option) for option in each.options))
        for each in said.questions
    ]


def _option(said: OptionSaid) -> KeptOption:
    changes = tuple(
        ChangeThings(things=tuple(each.tasks), **each.model_dump(exclude={"tasks"}, exclude_unset=True))
        for each in said.changes
    )
    return KeptOption(label=said.label, changes=changes)


def rules_as_things(said: RulesSaid, pieces: Mapping[int, UUID]) -> list[NewThing]:
    things = [
        NewThing(
            piece_ids=(pieces[each.of],),
            becomes=RuleBecomes(page=each.page, line=each.line),
            why=each.why,
            outcome=Outcome.PROPOSED,
        )
        for each in said.rules
    ]
    return [*things, *_out(said.left_out, pieces, {each.of for each in said.rules})]


def _out(said: Sequence[LeftOutSaid], pieces: Mapping[int, UUID], used: Collection[int]) -> list[NewThing]:
    """One whose text led to something isn't left out too: what was said of it is on that."""
    return [_left_out(each, pieces[each.of]) for each in said if each.of not in used]


def _left_out(said: LeftOutSaid, piece_id: UUID) -> NewThing:
    if not isinstance(said, TaskLeftOutSaid) or said.title is None:
        return left_out([piece_id], said.reason)
    becomes = TaskBecomes(title=said.title)
    return NewThing(piece_ids=(piece_id,), becomes=becomes, why=said.reason, outcome=Outcome.LEFT_OUT)
