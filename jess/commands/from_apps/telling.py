"""What Jess says of an app it read (features §4b): how much came beside what the app says there is, and what didn't."""

from collections.abc import Sequence
from typing import Any

from jess.commands.from_apps.kept import Index

_LISTED, _MOST_KEPT = 20, 1_000
_WHY = {
    "refused": "the app refused it",
    "too_long": "it is too long",
    "not_given": "the app has no way to give it",
}


def counts_of(index: Index) -> list[dict[str, Any]]:
    came, unread = index.came(), dict[str, int]()
    for kind, _ in index.unread:
        unread[kind] = unread.get(kind, 0) + 1
    kinds = dict.fromkeys([*came, *index.said, *unread])
    return [
        {"kind": kind, "came": came.get(kind, 0), "said": index.said.get(kind), "unread": unread.get(kind, 0)}
        for kind in kinds
    ]


def unread_of(index: Index) -> list[dict[str, Any]]:
    return [{"kind": kind, "id": each, "why": why} for (kind, each), why in index.unread.items()][:_MOST_KEPT]


def told_once_read(source: str, counts: Sequence[dict[str, Any]], unread: Sequence[dict[str, Any]]) -> str:
    if not any(each["came"] or each["said"] or each["unread"] for each in counts):
        return f"I read {source}, and found nothing to bring over."
    lines = [f"I read {source}. What came:", *(f"- {_counted(each)}" for each in counts)]
    if unread:
        lines += ["", "What I couldn't read:"]
        lines += [f"- {_named(each['kind'])} {each['id']}: {_WHY[each['why']]}" for each in unread[:_LISTED]]
        total = sum(each["unread"] for each in counts)
        lines += [f"- and {total - _LISTED} more"] if total > _LISTED else []
    return "\n".join(lines)


def _counted(count: dict[str, Any]) -> str:
    said, came = count["said"], count["came"]
    if said is None:
        return f"{_named(count['kind'])}: {came}. The app doesn't say how many there are"
    all_there = "all of them" if said == came else f"the app says there are {said}"
    return f"{_named(count['kind'])}: {came}, {all_there}"


def _named(kind: str) -> str:
    return kind.replace("_", " ").capitalize()
