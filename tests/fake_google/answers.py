"""Google's answers: the recorded ones (tests/recordings/google), and in their form, those no recording holds."""

import json
import re
from collections.abc import Mapping
from http import HTTPStatus
from pathlib import Path
from typing import Any

import httpx2

RECORDINGS = Path(__file__).parents[1] / "recordings" / "google"


def recording(name: str) -> dict[str, Any]:
    return json.loads((RECORDINGS / f"{name}.json").read_text(encoding="utf-8"))


def answer(name: str) -> httpx2.Response:
    recorded = recording(name)["response"]
    return httpx2.Response(recorded["status"], headers=recorded["headers"], json=recorded["body"])


def calendar_page(parameters: Mapping[str, str]) -> httpx2.Response:
    """The recorded page of the calendar list that these ask for."""
    return answer("calendars_page_2" if parameters.get("pageToken") else "calendars_page_1")


def refused(status: int, reason: str, message: str) -> httpx2.Response:
    """An error in Google's form."""
    each = {"message": message, "domain": "global", "reason": reason}
    return httpx2.Response(status, json={"error": {"code": status, "message": message, "errors": [each]}})


def with_fields(request: httpx2.Request, answered: httpx2.Response) -> httpx2.Response:
    """As Google answers a request for some fields alone: 204, with no body, when it has none of them to give."""
    fields = request.url.params.get("fields")
    if not fields or answered.status_code != HTTPStatus.OK:
        return answered
    while (outer := re.sub(r"\([^()]*\)", "", fields)) != fields:
        fields = outer
    asked = {re.split(r"[./]", each)[0] for each in fields.split(",")}
    # An empty list is one Google leaves out
    given = {name for name, value in answered.json().items() if value != []}
    return answered if "*" in asked or asked & given else httpx2.Response(HTTPStatus.NO_CONTENT)
