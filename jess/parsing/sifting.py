"""
What is in one file of a dump, in the confined process (tech §4.8): the things in it, without what looks like a secret.

A file is one thing, but a table (CSV, or lists of objects in JSON), of which each row is. Everything said of it, its
hashes included, is of its text once the secrets are out: they never leave this process.
"""

import csv
import hashlib
import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

from jess.parsing import kinds, mail
from jess.parsing.budget import within
from jess.parsing.keys import (
    REMOVED,
    find_secrets,
    is_secret_name,
    is_secret_under,
    may_be_secret_name,
    without_keys,
)
from jess.parsing.model import Asked, Limits, ParseError, Part, Problem, Secret, Sifted, Thing, WantedRow
from jess.parsing.tables import csv_lines, csv_without_columns, lines_without_columns

# Bytes that say how long what follows is, each way
LENGTH = 8
# Over it, a table is one thing: nobody goes through as many rows
_MOST_ROWS = 50_000
_LONGEST_ID = 200
_ID_NAMES = ("id", "_id", "uuid", "guid", "uid", "key", "identifier", "external_id")
# The only ids a column "key" is trusted to hold, "HOME-12": it may as well hold secrets
_KEY_OF_AN_ISSUE = re.compile(r"[A-Z][A-Z0-9_]{0,20}-\d{1,9}")
_A_SHEET = re.compile(r"(?:^|, )Sheet ")
# What a file of settings has beside its secrets: the names of what was taken out
_NAME_ALONE = re.compile(r"(?:export )?[\"']?[\w.-]+(?: [\w.-]+)*[\"']?\s*[:=][\s\"',;]*")
_COMMENT = ("#", "//", ";")


@dataclass
class _Table:
    # Of the lists in one JSON file; "" for a file that is one table
    name: str
    rows: list[dict[str, Any]]


@dataclass
class _Cleaned:
    value: Any
    secrets: list[Secret] = field(default_factory=list)


def sift(content: bytes, asked: Asked, limits: Limits) -> Sifted:
    """The things in it, or the text that is asked for."""
    if (decoded := _own_text(content)) is None:
        return _document(content, limits, text=asked.text)
    media_type, tables, rest = _tables(decoded, is_csv=asked.is_csv)
    if asked.wanted is not None:
        return Sifted(media_type=media_type, readable=True, text=_row_text(tables, asked.wanted))
    if tables or rest is not None:
        rest_text = None if rest is None else _json(rest.value, indent=1)
        if asked.text:
            return Sifted(media_type=media_type, readable=True, text=rest_text or "")
        things = [thing for table in tables for thing in _rows(table)]
        if rest is not None and rest_text is not None:
            things.append(Thing(sha256=_hash(rest_text), secrets=rest.secrets, only_secrets=_only_secrets(rest)))
        return Sifted(media_type=media_type, readable=True, things=things)
    # A CSV here is one too long to go through its rows
    decoded, columns = csv_without_columns(decoded) if asked.is_csv else lines_without_columns(decoded, is_sheet=False)
    found = find_secrets(decoded)
    clean = without_keys(decoded, found)
    if asked.text:
        return Sifted(media_type=media_type, readable=True, text=clean)
    secrets = [Secret(name=key.name, place=place) for key, place in zip(found, _lines(decoded, found), strict=True)]
    secrets += [Secret(name="Password", place=_label(each)) for each in columns]
    thing = Thing(sha256=_hash(clean), secrets=secrets, only_secrets=bool(found) and _is_only_secrets(clean))
    return Sifted(media_type=media_type, readable=True, things=[thing])


def _own_text(content: bytes) -> str | None:
    """Of a file that is a text. An email's attachments are not in its own."""
    if kinds.has_magic(content) or mail.is_email(content) or (text := kinds.decoded(content)) is None:
        return None
    return text.encode("utf-8", "replace").decode("utf-8").replace("\0", "")


def _document(content: bytes, limits: Limits, *, text: bool) -> Sifted:
    """Read as a file you add is. Its hash is of all of it: its pictures count too."""
    try:
        parsed = kinds.read(content, limits)
    except ParseError as error:
        if error.code in {Problem.TOOK_TOO_LONG, Problem.TOO_MUCH_MEMORY}:
            raise
        parsed = None
    readable = parsed is not None and parsed.readable
    secrets: list[Secret] = []
    said: list[str] = []
    for part in parsed.parts if parsed is not None else []:
        clean, columns = _without_columns(part)
        secrets += [Secret(name="Password", place=within(_label(part.label), _label(each))) for each in columns]
        found = find_secrets(clean)
        lines = _lines(clean, found)
        secrets += [
            Secret(name=key.name, place=within(_label(part.label), place))
            for key, place in zip(found, lines, strict=True)
        ]
        said.append("\n".join(each for each in (_label(part.label), without_keys(clean, found)) if each))
    media_type = parsed.media_type if parsed is not None else kinds.UNKNOWN
    if text:
        return Sifted(media_type=media_type, readable=readable, text="\n\n".join(said) if readable else None)
    thing = Thing(sha256=hashlib.sha256(content).hexdigest(), secrets=secrets)
    return Sifted(media_type=media_type, readable=readable, things=[thing])


def _without_columns(part: Part) -> tuple[str, list[str]]:
    if part.label.casefold().endswith((".csv", ".tsv")):
        return csv_without_columns(part.text)
    return lines_without_columns(part.text, is_sheet=_A_SHEET.search(part.label) is not None)


def _tables(text: str, *, is_csv: bool) -> tuple[str, list[_Table], _Cleaned | None]:
    """Its type, the tables in it, and of a JSON file what is in none of them."""
    if text.lstrip()[:1] in {"{", "["}:
        try:
            value = json.loads(text)
        except ValueError, RecursionError:
            return _json_lines(text)
        tables, rest = _of_json(value)
        return "application/json", tables, None if rest is None else _cleaned(rest)
    if is_csv and (table := _of_csv(text)) is not None:
        return "text/csv", [table], None
    return "text/plain", [], None


def _json_lines(text: str) -> tuple[str, list[_Table], _Cleaned | None]:
    """One object on each line."""
    try:
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    except ValueError, RecursionError:
        return "text/plain", [], None
    return (
        ("application/json", [_Table("", rows)], None) if _are_rows(rows) else ("application/json", [], _cleaned(rows))
    )


def _are_rows(value: Any) -> bool:  # noqa: ANN401 - of any JSON
    return isinstance(value, list) and 0 < len(value) <= _MOST_ROWS and all(isinstance(row, dict) for row in value)


def _of_json(value: Any) -> tuple[list[_Table], Any]:  # noqa: ANN401 - any JSON
    """Its tables, and the rest: all of it when it has none."""
    if _are_rows(value):
        return [_Table("", value)], None
    if isinstance(value, dict):
        tables = [_Table(str(name), rows) for name, rows in value.items() if _are_rows(rows)]
        names = {table.name for table in tables}
        if tables:
            return tables, {name: each for name, each in value.items() if name not in names} or None
    return [], value


def _of_csv(text: str) -> _Table | None:
    try:
        lines = [row for row in csv_lines(text)[1] if any(row)]
    except csv.Error:
        return None
    if not 1 < len(lines) <= _MOST_ROWS + 1:
        return None
    names: list[str] = []
    for column, name in enumerate(lines[0], start=1):
        said = name.strip() or f"Column {column}"
        names.append(said if said not in names else f"{said} ({column})")
    rows = [
        dict(zip([*names, *(f"Column {n + 1}" for n in range(len(names), len(row)))], row, strict=False))
        for row in lines[1:]
    ]
    return _Table("", rows)


def _rows(table: _Table) -> Iterator[Thing]:
    cleaned = [_cleaned(row) for row in table.rows]
    ids = _ids([each.value for each in cleaned])
    name = _name(table.name) or None
    for number, (each, found_id) in enumerate(zip(cleaned, ids, strict=True), start=1):
        yield Thing(
            table=name,
            row=number,
            external_id=found_id,
            sha256=_hash(_json(each.value)),
            secrets=each.secrets,
            only_secrets=_only_secrets(each),
        )


def _only_secrets(cleaned: _Cleaned) -> bool:
    return bool(cleaned.secrets) and not any(each.replace(REMOVED, "").strip() for each in _values(cleaned.value))


def _row_text(tables: list[_Table], wanted: WantedRow) -> str:
    table = next((each for each in tables if (_name(each.name) or None) == wanted.table), None)
    if table is None or not 0 < wanted.row <= len(table.rows):
        raise ParseError(Problem.DAMAGED)
    return _json(_cleaned(table.rows[wanted.row - 1]).value, indent=1)


def _ids(rows: list[dict[str, Any]]) -> list[str] | list[None]:
    """The column that tells the rows apart, by its name, when every row has another value there."""
    names = {name.strip().casefold(): name for name in rows[0]}
    for name in _ID_NAMES:
        values = [row.get(names[name]) for row in rows] if name in names else []
        said = [str(each).strip() for each in values if isinstance(each, str | int) and not isinstance(each, bool)]
        if name == "key" and not all(_KEY_OF_AN_ISSUE.fullmatch(each) for each in said):
            continue
        if len(said) == len(rows) == len(set(said)) and all(0 < len(each) <= _LONGEST_ID for each in said):
            return said
    return [None] * len(rows)


def _cleaned(value: Any) -> _Cleaned:  # noqa: ANN401 - any JSON
    """What it holds without its secrets: by what they look like, and by the name of what holds them."""
    done = _Cleaned(None)
    done.value = _without(value, "", done.secrets.append, under="")
    return done


def _without(value: Any, place: str, tell: Callable[[Secret], None], *, under: str) -> Any:  # noqa: ANN401 - any JSON
    """`under`: the name that makes a secret of it, of what holds it."""
    if isinstance(value, dict):
        return {
            _name(name): _without(each, within(place, _name(name)), tell, under=_secret_name(name, under))
            for name, each in value.items()
        }
    if isinstance(value, list):
        return [_without(each, place, tell, under=under) for each in value]
    if isinstance(value, bool) or not isinstance(value, str | int):
        return value
    if is_secret_under(under, str(value)):
        tell(Secret(name="Password", place=_label(place)))
        return REMOVED
    if isinstance(value, int):
        return value
    value, columns = lines_without_columns(value, is_sheet=False)
    for column in columns:
        tell(Secret(name="Password", place=_label(within(place, column))))
    found = find_secrets(value)
    for key in found:
        tell(Secret(name=key.name, place=_label(place)))
    return without_keys(value, found).replace("\0", "")


def _secret_name(name: str, under: str) -> str:
    if is_secret_name(name):
        return name
    return under or (name if may_be_secret_name(name) else "")


def _values(value: Any) -> Iterator[str]:  # noqa: ANN401 - any JSON
    if isinstance(value, dict | list):
        for each in value.values() if isinstance(value, dict) else value:
            yield from _values(each)
    elif value is not None:
        yield str(value)


def _name(name: str) -> str:
    """Of a table or a field: someone may have a key there too."""
    return without_keys(name, find_secrets(name)).replace("\0", "")[:_LONGEST_ID]


def _label(place: str) -> str:
    return _name(" ".join(place.split()))


def _lines(text: str, found: list[Any]) -> list[str]:
    places, at, line = [], 0, 1
    for key in found:
        line += text.count("\n", at, key.start)
        at = key.start
        places.append(f"line {line}")
    return places


def _is_only_secrets(clean: str) -> bool:
    lines = (line.strip() for line in clean.replace(REMOVED, "").splitlines())
    return not any(
        re.search(r"\w", line) and not line.startswith(_COMMENT) and _NAME_ALONE.fullmatch(line) is None
        for line in lines
    )


def _json(value: Any, indent: int | None = None) -> str:  # noqa: ANN401 - any JSON
    text = json.dumps(value, ensure_ascii=False, sort_keys=indent is None, indent=indent)
    return text.encode("utf-8", "replace").decode("utf-8")


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
