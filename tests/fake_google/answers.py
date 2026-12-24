"""Google's answers: the recorded ones (tests/recordings/google), and in their form, those no recording holds."""

import json
from collections.abc import Mapping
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
