"""Asks several addresses at once, and prints what answered each as JSON: its status and its first words, or none."""

import json
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import override

_MOST_WORDS = 4_000


class _Stay(urllib.request.HTTPRedirectHandler):
    @override
    def redirect_request(self, *_: object, **__: object) -> None:  # pyright: ignore[reportIncompatibleMethodOverride]
        return None


def _asked(address: str, seconds: float) -> dict[str, object]:
    try:
        with urllib.request.build_opener(_Stay).open(address, timeout=seconds) as answer:
            return {"status": answer.status, "words": answer.read(_MOST_WORDS).decode("utf-8", "replace")}
    except urllib.error.HTTPError as error:
        return {"status": error.code}
    except Exception:  # noqa: BLE001 - whatever stopped it, nothing answered
        return {"status": None}


if __name__ == "__main__":
    seconds, addresses = float(sys.argv[1]), sys.argv[2:]
    with ThreadPoolExecutor(len(addresses)) as at_once:
        print(json.dumps(list(at_once.map(lambda each: _asked(each, seconds), addresses))))  # noqa: T201 - its answer
