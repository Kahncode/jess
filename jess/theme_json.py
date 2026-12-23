"""
A theme's `theme.json` (tech §1.19, D60): the assistant's name, logo and app icon, beside its CSS.

Code acts on it, so unlike the CSS it is validated, at upload and again at Keep: unknown keys, a name that isn't plain
text, a file that isn't in the theme's folder or isn't the right kind are refused with a reason. Read back, what no
longer holds falls back to Jess's own, field by field, so a theme edited by hand can never break the app.
"""

import json
import re
import unicodedata
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from jess.commands.layer import CommandError

THEME_JSON = "theme.json"
DEFAULT_NAME = "Jess"
NAME_LIMIT = 24
ICON_MIN = 512
LOGO_SUFFIXES = (".svg", ".png", ".webp")
_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_PNG = b"\x89PNG\r\n\x1a\n"
# The signature, then the IHDR chunk's length, type, width and height
_PNG_HEADER = 24

# The content of a file of the theme's folder by its name, or None when there is none
type Reader = Callable[[str], bytes | None]


class BadThemeJsonError(CommandError):
    status = 422
    code = "theme_json"


class ThemeJson(BaseModel):
    """What `theme.json` may hold, each optional: whatever it leaves out is Jess's own."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str | None = None
    logo: str | None = None
    icon: str | None = None

    @field_validator("name")
    @classmethod
    def _plain_name(cls, name: str | None) -> str | None:
        if name is None:
            return None
        name = name.strip()
        if not 1 <= len(name) <= NAME_LIMIT:
            msg = f"name is 1 to {NAME_LIMIT} characters"
            raise ValueError(msg)
        if any(char in "<>" or unicodedata.category(char) in {"Cc", "Zl", "Zp"} for char in name):
            msg = "name is plain text, with no markup nor line break"
            raise ValueError(msg)
        return name

    @field_validator("logo", "icon")
    @classmethod
    def _one_file(cls, name: str | None) -> str | None:
        if name is not None and not _FILE.fullmatch(name):
            msg = f"{name!r} isn't the name of a file in the theme's folder, such as logo.png"
            raise ValueError(msg)
        return name


def png_size(content: bytes) -> tuple[int, int] | None:
    """A PNG's width and height, from its header, or None if it isn't one."""
    if not content.startswith(_PNG) or content[12:16] != b"IHDR" or len(content) < _PNG_HEADER:
        return None
    return int.from_bytes(content[16:20]), int.from_bytes(content[20:_PNG_HEADER])


def _reason(error: ValidationError) -> str:
    first = error.errors()[0]
    where = ".".join(str(part) for part in first["loc"])
    if first["type"] == "extra_forbidden":
        return f"theme.json has no {where}: it takes name, logo and icon"
    if first["type"] == "value_error":
        return f"theme.json: {first['msg'].removeprefix('Value error, ')}"
    return f"theme.json: {where or 'the file'}: {first['msg']}"


def parse(content: bytes) -> ThemeJson:
    """The model, or a refusal saying what is wrong."""
    try:
        return ThemeJson.model_validate_json(content)
    except ValidationError as error:
        raise BadThemeJsonError(_reason(error)) from error


def check_logo(name: str, content: bytes | None) -> None:
    if Path(name).suffix.lower() not in LOGO_SUFFIXES:
        msg = f"theme.json: the logo is an SVG, PNG or WebP file, and {name} is none of them"
        raise BadThemeJsonError(msg)
    if content is None:
        msg = f"theme.json: the logo, {name}, isn't in the theme: add it first"
        raise BadThemeJsonError(msg)


def check_icon(name: str, content: bytes | None) -> None:
    if content is None:
        msg = f"theme.json: the icon, {name}, isn't in the theme: add it first"
        raise BadThemeJsonError(msg)
    size = png_size(content)
    if size is None or size[0] != size[1] or size[0] < ICON_MIN:
        msg = f"theme.json: the icon is a square PNG of at least {ICON_MIN} px, and {name} isn't"
        raise BadThemeJsonError(msg)


def check(theme: ThemeJson, read: Reader) -> None:
    """Refuse a `theme.json` whose files aren't in the folder, or aren't the right kind."""
    if theme.logo is not None:
        check_logo(theme.logo, read(theme.logo))
    if theme.icon is not None:
        check_icon(theme.icon, read(theme.icon))


def check_replaced(theme: ThemeJson, name: str, content: bytes) -> None:
    """A file `theme.json` names is replaced: the new one must still fit its use."""
    if name == theme.logo:
        check_logo(name, content)
    if name == theme.icon:
        check_icon(name, content)


def usable(read: Reader) -> ThemeJson:
    """A folder's `theme.json` as it can be used: a field that no longer holds is left out, so it is Jess's own."""
    content = read(THEME_JSON)
    if content is None:
        return ThemeJson()
    try:
        theme = ThemeJson.model_validate(json.loads(content))
    except ValueError:
        return ThemeJson()
    kept = theme.model_dump()
    for field, checker in (("logo", check_logo), ("icon", check_icon)):
        name = kept[field]
        if name is None:
            continue
        try:
            checker(name, read(name))
        except BadThemeJsonError:
            kept[field] = None
    return ThemeJson(**kept)
