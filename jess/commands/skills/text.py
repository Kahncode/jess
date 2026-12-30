"""A skill as you edit it, as a page: when to use it, and its text. The scripts it calls and its space stay as written."""

from typing import Annotated

from pydantic import BaseModel, StringConstraints

from jess.commands.skills.recorded import Skills, content_of
from jess.db.skill_models import SkillRow
from jess.skills.written import BadSkillError, Content, Header, header_of, split, written_as


class SkillText(BaseModel):
    """A skill as you edit it."""

    # When to use it, on one line
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2_000)]
    # Its text, Markdown
    body: Annotated[str, StringConstraints(max_length=60_000)]


def seen_of(skills: Skills, row: SkillRow) -> Content:
    """What the folder holds: what you see, in use or not."""
    return skills.folder.get(row.name, content_of(row))


def readable(name: str, row: SkillRow | None, content: Content) -> tuple[Header, str]:
    """What it says of itself, and its text. A header that can't be read is made of what is known of the skill."""
    text = (content.text or "").replace("\0", "")
    try:
        header = header_of(text)
    except BadSkillError:
        about = {"description": row.description or "" if row else "", "scripts": list(row.scripts) if row else []}
        header = Header.model_construct(name=name, space=None, **about)
    return header, split(text)[1]


def rewritten(name: str, row: SkillRow | None, was: Content, text: SkillText) -> Content:
    header, _ = readable(name, row, was)
    said = header.model_copy(update={"name": name, "description": text.description})
    return Content(written_as(said, text.body), was.example)


def as_text(name: str, row: SkillRow | None, content: Content) -> SkillText:
    """Whatever its limits: what is over one is shown too."""
    header, body = readable(name, row, content)
    return SkillText.model_construct(description=header.description, body=body)
