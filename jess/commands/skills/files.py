"""The skills' files in `skills/prose/` of the data repository, read and written as the brain's are, never through a link."""

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.files import BrainFiles
from jess.commands.library.files import LibraryUnavailableError, in_files
from jess.data_repo import Area, DataRepo
from jess.db.database import data_root
from jess.skills.written import Content, skill_of


class SkillFiles(BrainFiles):
    def checked(self, path: str) -> str:
        if skill_of(path) is None:
            msg = f"{path} is no file of a skill"
            raise LibraryUnavailableError(msg)
        return path

    def is_one(self, path: str) -> bool:
        return skill_of(path) is not None


def skill_files(session: AsyncSession) -> SkillFiles:
    if (root := data_root(session)) is None:
        msg = "There is no data folder to keep skills in"
        raise LibraryUnavailableError(msg)
    return SkillFiles(DataRepo(root), Area.SKILL)


async def in_folder(files: SkillFiles) -> dict[str, Content]:
    """What each skill's files hold there, by its name. What isn't text shows as such, and is never in use."""
    found: dict[str, Content] = {}
    for path, content in (await in_files(files.pages)).items():
        name = skill_of(path)
        assert name is not None  # noqa: S101 - `pages` gives no other
        found[name] = _with(found.get(name, Content()), path, content.decode("utf-8", "replace"))
    return found


def _with(content: Content, path: str, text: str) -> Content:
    # An example without its text is no skill, and is kept as it is until there is one
    return Content(text, content.example) if path.endswith(".md") else Content(content.text, text)
