"""
A plan shown before it is written, as the first one is (features §7): the plan, and what it was made from.

Your yes writes it exactly as shown, while what it was made from is still the same: read again for the same moment, it
has the same digest.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict

from jess.commands.planning.gathering import Gathered
from jess.commands.planning.writing import Changes
from jess.solver import Plan

# Nothing is planned sooner, so there is time to read it before its first block starts
TIME_TO_READ = timedelta(minutes=15)


class Draft(BaseModel):
    """Stored in `plan_runs.draft`."""

    model_config = ConfigDict(frozen=True)
    # The moment it was planned for
    now: datetime
    made_from: str
    plan: Plan


def digest_of(gathered: Gathered) -> str:
    """The same for two that are equal, in any process: no order counts."""
    return hashlib.sha256(json.dumps(_plain(gathered)).encode()).hexdigest()


def _plain(value: Any) -> Any:  # noqa: ANN401 - any part of what was gathered
    if isinstance(value, BaseModel):
        return _plain({name: getattr(value, name) for name in type(value).model_fields})
    if is_dataclass(value):
        return _plain({each.name: getattr(value, each.name) for each in fields(value) if each.compare})
    if isinstance(value, Mapping):
        return _in_order([_plain(key), _plain(each)] for key, each in value.items())
    if isinstance(value, (tuple, list, set, frozenset)):
        return _in_order(map(_plain, value))
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    return str(value)


def _in_order(values: Any) -> list[Any]:  # noqa: ANN401
    return sorted(values, key=json.dumps)


def has_begun(changes: Changes, now: datetime) -> bool:
    """Whether one of its times, or of the blocks it moves, is no longer to come."""
    planned = [to.starts_at for to, _ in changes.added] + [to.starts_at for _, to, _ in changes.moved]
    before = [each.starts_at for each in (*changes.removed, *(old for old, *_ in changes.moved))]
    return any(each is not None and each <= now for each in (*planned, *before))
