"""What a model that sorts answers, in short."""

import json
from typing import Any

from tests.fake_openrouter import Reply, calls

_FIELDS = ("what", "owner", "project", "labels", "due", "minutes", "place", "windows", "same_as")


def option(label: str, **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"label": label, **changes}


def asks(title: str, *options: dict[str, Any]) -> dict[str, Any]:
    return {"title": title, "options": list(options)}


def thing(title: str, *, unclear: list[str] | None = None, **read: Any) -> dict[str, Any]:  # noqa: ANN401
    """Sure of everything, but what is `unclear`."""
    sure = {name: "unclear" if name in (unclear or ()) else "clear" for name in _FIELDS}
    return {"said": title, "what": "task", "title": title, "sure": sure} | json.loads(json.dumps(read))


def found(*things: dict[str, Any]) -> Reply:
    return calls("final_result", things=list(things))
