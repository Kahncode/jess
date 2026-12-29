"""
What is written as a secret in a text, whatever it looks like (tech §4.8): for a dump, which nobody goes through with you.
"""

import re
from collections.abc import Iterator

from jess.parsing.keys import FoundKey, find_keys, without_keys
from jess.parsing.secret_names import MORE, NAME_FIELD, NAMES_ONE, VALUE_FIELD, is_secret_under, is_secret_value

# One of these is in each of them: a text without any, as most are, needs no slower look
_IN_NAMES = ("pass", "pwd", "secret", "token", "credential", "key")
# A program that reads it from elsewhere, and nothing more: a second argument may be the secret itself
_LOOKED_UP = (
    r"(?:[a-z_]\w*\.)*(?:environ|getenv|env|config|settings|secrets|getpass|get_secret)(?:\.get)?"
    r"""(?:\((?:"[a-z_][\w.-]*"|'[a-z_][\w.-]*')?\)|\[(?:"[a-z_][\w.-]*"|'[a-z_][\w.-]*')\])[ \t]*(?=[,;)\]}#\r\n]|\Z)"""
)
_AFTER_NAME = rf"""["']?[ \t]*(?>=>|:=|=|:)(?>[ \t]*)(?!{_LOOKED_UP})"""
_NAMED = re.compile(
    rf"""(?P<name>{NAMES_ONE})(?P<more>{MORE}){_AFTER_NAME}"""
    r"""(?:"(?P<double>(?:[^"\\\n]|\\.){4,})"(?=[\s,;:)\]}>&|"'`]|\Z)"""
    r"""|'(?P<single>(?:[^'\\\n]|\\.){4,})'(?=[\s,;:)\]}>&|"'`]|\Z)"""
    # What a program calls, with the rest of the line: the secret may be in it
    r"""|(?P<call>[a-z_][\w.]*[(\[][^\n]{0,500})|(?P<bare>["'](?!["'])\S{4,}|[^\s"',;]\S{3,}))""",
    re.IGNORECASE,
)
# A line of settings, whose value is all that follows: "DB_PASSWORD=…", "export TOKEN=…", "# old_password = …"
_SETTING = re.compile(
    rf"""^[^=\n({{\[,;?&]*?(?P<name>{NAMES_ONE})(?P<more>{MORE})["']?[ \t]*(?::=|=(?![=>]))(?>[ \t]*)"""
    rf"""(?!{_LOOKED_UP})(?P<value>\S[^\n]*)""",
    re.IGNORECASE | re.MULTILINE,
)
# In notes, on a command's line and in XML: "**Password:** `…`", "Password:" above it, "the password is …",
# "--password …", "<password>…</password>". With nothing plainer to go by, only what has a letter and a digit
_IN_WORDS = re.compile(
    rf"""(?P<name>{NAMES_ONE})(?P<more>{MORE})(?:["'`*_]*+(?:"""
    r"""[ \t]*+[:=][ \t"'`*_]*+(?:(?<!=)\r?\n[ \t>*`-]*+(?![\w. -]+[:=]))?"""
    r"""|[ \t]++(?:(?:is|est|ist)[ \t]++)?["'`*_]*+(?!https?:))|>\s*+)"""
    rf"""(?!{_LOOKED_UP})(?=[^\s"'`<|]{{0,200}}\d)(?=[^\s"'`<|]{{0,200}}[a-z])"""
    r"""(?P<value>[^\s"'`<|]{6,})(?<![.,;:)\]}*_])""",
    re.IGNORECASE,
)
_QUOTED = re.compile(r"""(["'])(?P<inside>(?:(?!\1)[^\\]|\\.)*)\1[ \t,;)\]}]*(?:(?:#|//)[^\n]*)?""")
_IN_ADDRESS = re.compile(r"://[^\s/:@]{0,200}:(?P<value>[^\s/@]{1,500})@")
_BEARER = re.compile(r"\b(?:Bearer|Basic)[ \t]+(?=[A-Za-z._~+/=-]*\d)(?P<value>[A-Za-z0-9._~+/=-]{16,})")

# The fields of an entry, "name: DB_PASSWORD" and "value: …", as JSON, YAML, TOML, XML or attributes have them
_NEXT_FIELD = r"""[,;]?[ \t]{1,9}+["'{]{0,2}[\w-]{1,60}+["']?[ \t]{0,9}[:=]"""
_FIELD = re.compile(
    rf"""(?<![\w/-])(?:(?P<is_name>{NAME_FIELD})|{VALUE_FIELD})"""
    # In YAML it may start on the next line
    r"""(?:["']?[ \t]*+(?:=>|=|:)[ \t]*+(?:[|>][+-]?[ \t]*+\r?\n[ \t]++)?|>\s*+)"""
    r"""(?:"(?P<double>(?:[^"\\\n]|\\.)*)"|'(?P<single>(?:[^'\\\n]|\\.)*)'"""
    rf"""|(?P<bare>(?:\$?\{{{{1,2}}[^}}\n]{{0,200}}\}}{{1,2}}|(?!{_NEXT_FIELD}|</|/>|[}}\]][ \t]{{0,9}}(?:[,}}\])\r\n]|\Z))[^\n])+))""",
    re.IGNORECASE,
)
# Between two entries: a brace that closes, the end of a tag, the next of a list, or an empty line
_NEXT_ENTRY = re.compile(r"\}|/>|\n[ \t]*-|\n[ \t]*\r?\n")
_FARTHEST = 500
# Of a file: "csv", "docx"
_ENDING = re.compile(r"\.[a-z][a-z0-9]{0,3}$", re.IGNORECASE)
_WORDS_AFTER = re.compile(r"[,.]?[ \t]+\w")


def find_secrets(text: str) -> list[FoundKey]:
    """The known formats, and what is written as a secret: named so, in an address, or in a request's header."""
    found = [*_plainly(text), *_values(_BEARER, text)]
    if _names_one(text):
        found += [*_values(_IN_WORDS, text), *_named_beside(text)]
    return _apart(found)


def clean_name(name: str) -> str:
    """
    A name, as of a field, a table or a source, without the secret someone may have put in it.

    Not by the words around it: "Passwords 2026b" names a list, though in a note "password hunter22" is one.
    """
    return without_keys(name, _apart(_plainly(name)))


def clean_path(path: str) -> str:
    """The same of each folder and of the file, which keeps its ending."""
    *folders, file = path.split("/")
    ending = _ENDING.search(file)
    stem = file if ending is None else file[: ending.start()]
    return "/".join([*map(clean_name, folders), clean_name(stem) + ("" if ending is None else ending[0])])


def _apart(found: list[FoundKey]) -> list[FoundKey]:
    """Those that overlap are one, called as the first."""
    apart: list[FoundKey] = []
    for each in sorted(found, key=lambda key: key.start):
        if apart and each.start < apart[-1].end:
            apart[-1] = apart[-1].model_copy(update={"end": max(each.end, apart[-1].end)})
        else:
            apart.append(each)
    return apart


def _plainly(text: str) -> list[FoundKey]:
    """The known formats first: of two at one place, theirs is the name."""
    found = [*find_keys(text), *_values(_IN_ADDRESS, text)]
    return [*found, *_named_as_secrets(text)] if _names_one(text) else found


def _names_one(text: str) -> bool:
    folded = text.casefold()
    return any(each in folded for each in _IN_NAMES)


def _values(pattern: re.Pattern[str], text: str) -> Iterator[FoundKey]:
    for match in pattern.finditer(text):
        named = match["name"] if "name" in pattern.groupindex else ""
        if is_secret_value(named + (match["more"] if named else ""), match["value"]):
            yield FoundKey(
                name=_said(named) if named else "Password", start=match.start("value"), end=match.end("value")
            )


def _named_as_secrets(text: str) -> Iterator[FoundKey]:
    for match in _SETTING.finditer(text):
        value = match["value"].rstrip()
        start = match.start("value")
        if (quoted := _QUOTED.fullmatch(value)) is not None:
            value, start = quoted["inside"], start + quoted.start("inside")
        if is_secret_value(match["name"] + match["more"], value.split(" #")[0].rstrip(" ,;")):
            yield FoundKey(name=_said(match["name"]), start=start, end=start + len(value))
    for match in _NAMED.finditer(text):
        group = next(each for each in ("double", "single", "call", "bare") if match[each] is not None)
        # What closes the words around it is not of it
        whole = match[group].rstrip(" \t\r,;\"')") if group == "bare" else match[group].rstrip()
        value = whole.rstrip(" \t\r,;\"')]}") if group == "bare" else whole
        if all(is_secret_value(match["name"] + match["more"], each) for each in (whole, value)) and not (
            group == "bare" and _is_prose(text, match, value)
        ):
            start = match.start(group)
            yield FoundKey(name=_said(match["name"]), start=start, end=start + len(value))


def _named_beside(text: str) -> Iterator[FoundKey]:
    """The values whose name is in another field of the same entry, before it or else right after."""
    names: list[str] = []
    waiting: tuple[int, str] | None = None
    end, after_value = 0, False
    for match in _FIELD.finditer(text):
        if match.start() - end > _FARTHEST or _NEXT_ENTRY.search(text, end, match.start()):
            names, waiting, after_value = [], None, False
        end = match.end()
        group = next(each for each in ("double", "single", "bare") if match[each] is not None)
        start, said = match.start(group), match[group].rstrip()
        if match["is_name"] is None:
            after_value = True
            if not names:
                waiting = start, said
            elif any(is_secret_under(each, said) for each in names):
                yield FoundKey(name="Password", start=start, end=start + len(said))
        elif waiting is not None:
            if is_secret_under(said, waiting[1]):
                yield FoundKey(name="Password", start=waiting[0], end=waiting[0] + len(waiting[1]))
                waiting = None
        else:
            names, after_value = [said] if after_value else [*names, said], False


def _said(name: str) -> str:
    return " ".join(re.split(r"[ _-]+", name)).capitalize()


def _is_prose(text: str, match: re.Match[str], value: str) -> bool:
    """`password: change it every month`."""
    after = match.start("bare") + len(value)
    return value.isalpha() and value.islower() and _WORDS_AFTER.match(text, after) is not None
