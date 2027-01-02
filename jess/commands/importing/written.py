"""What a model wrote in the place of an old script or skill (tech §4.6), and whether it is its own and not a copy."""

from collections.abc import Collection, Iterable
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from jess.commands.importing.work import Does
from jess.library.described import misshapen
from jess.library.tree import Tree, script_path, test_of
from jess.skills.written import BadSkillError, Content, read_skill, text_path

# Of the lines that say something: this share of them, and it is the old one under a new name
_COPIED, _FEW_LINES, _SHORT = 0.7, 4, 8


def _plain(text: str) -> str:
    return text.replace("\0", "")


_Text = Annotated[str, Field(max_length=60_000), AfterValidator(_plain)]


class _Written(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ScriptWritten(_Written):
    # The whole of the script, then of its tests
    code: _Text
    tests: _Text

    def files(self, name: str) -> dict[str, str]:
        path = script_path(name)
        return {path: self.code, test_of(path): self.tests}


class SkillWritten(_Written):
    # The whole SKILL.md, then its recorded example
    text: _Text
    example: _Text

    def files(self, name: str) -> dict[str, str]:
        return {path: each for path, each in self.content.files(name).items() if each is not None}

    @property
    def content(self) -> Content:
        return Content(self.text, self.example)


class MissingSaid(_Written):
    missing: Does


def script_problem(said: ScriptWritten, name: str, tree: Tree, old: Iterable[str]) -> str | None:
    """`tree`: the library with it."""
    paths = dict.fromkeys(said.files(name))
    wrong = [each for each in misshapen(tree) if each.partition(":")[0] in paths]
    if is_copy(said.code, old):
        wrong.append("It is the old script again: write yours, from what it does")
    return "\n".join(wrong) or None


def skill_problem(said: SkillWritten, name: str, scripts: Collection[str], old: Iterable[str]) -> str | None:
    """`scripts`: those there are, which it may call."""
    try:
        header = read_skill(name, said.content)
    except BadSkillError as error:
        return str(error)
    if gone := sorted(set(header.scripts) - set(scripts)):
        return f"There is no script {', '.join(gone)}"
    if header.space is not None:
        return "It is for every space: leave `space` out"
    if is_copy(said.text, old):
        return f"{text_path(name)} is the old skill again: write yours, from what it does"
    return None


def is_copy(new: str, old: Iterable[str]) -> bool:
    """Whether most of its lines are those of one of the old ones, or most of an old one's lines are in it."""
    mine = _lines(new)
    for each in old:
        theirs = _lines(each)
        both = len(mine & theirs)
        if min(len(mine), len(theirs)) < _FEW_LINES:
            # Too little to tell a copy from chance, but for the very same
            if theirs and theirs == mine:
                return True
        elif both >= _COPIED * min(len(mine), len(theirs)):
            return True
    return False


def _lines(text: str) -> set[str]:
    """Those that say something, however they are set out."""
    lines = {" ".join(each.split()) for each in text.splitlines()}
    return {each for each in lines if len(each) >= _SHORT and not each.startswith(("import ", "from ", "#!"))}
