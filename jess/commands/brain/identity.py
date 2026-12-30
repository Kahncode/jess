"""
The id in the frontmatter of a person's or a company's page: which row it is, whatever the file is named.

    jess_id: 0199d1a4-6c1e-7cc0-b0a5-0d3f2f3f7a11

Jess writes it when the page is made, or found made by hand, so a file renamed by hand is still the same person, with
their hours and addresses (features §16c). Under a key of Jess's own: an `id` there is yours.
"""

import re
from uuid import UUID

from jess.commands.brain.entries import line_break
from jess.commands.brain.page import BOM, Page

_KEY = re.compile(r"^jess_id:")
_ID = re.compile(r"^jess_id:[ \t]*[\"']?([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})[\"']?[ \t]*$")


def id_of(page: Page) -> UUID | None:
    return next((UUID(m[1]) for line in page.lines[1 : page.body] if (m := _ID.match(line.rstrip()))), None)


def with_id(page: Page, page_id: UUID | None) -> Page:
    """The page with this id and no other. None: with none."""
    if id_of(page) == page_id:
        return page
    before = [line for line in page.lines[: page.body] if not _KEY.match(line)]
    after = page.lines[page.body :]
    if page_id is None:
        return Page((*before, *after))
    end = line_break(page.lines[0]) if page.lines else "\n"
    line = f"jess_id: {page_id}{end}"
    if before:
        return Page((*before[:-1], line, before[-1], *after))
    # What marks the file's encoding stays its first character
    mark = BOM if after and after[0].startswith(BOM) else ""
    rest = (after[0].removeprefix(BOM), *after[1:]) if after else ()
    return Page((f"{mark}---{end}", line, f"---{end}", *rest))
