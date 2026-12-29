"""
Asks each search engine named, at once, and prints what each answered as JSON: its results, none, or a refusal.

The library is in the sandbox's image (`jess_sandbox/Dockerfile`). It gives up on whatever isn't a page of results.
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ddgs.engines import ENGINES

_SECONDS = 15
_MOST_RESULTS = 10


def _asked(name: str, query: str) -> list[dict[str, str]] | None:
    """None: it refused, or gave no answer."""
    # The run's way out, and the one authority it trusts: the library reads neither from the environment
    proxy, trusted = os.environ.get("HTTPS_PROXY"), os.environ.get("SSL_CERT_FILE")
    try:
        engine: Any = ENGINES["text"][name](proxy=proxy, timeout=_SECONDS, verify=trusted or True)
        found = engine.search(query)
    except Exception:  # noqa: BLE001 - whatever stopped it, this engine gave nothing
        return None
    if found is None:
        return None
    return [{"address": each.href, "title": each.title, "text": each.body} for each in found[:_MOST_RESULTS]]


if __name__ == "__main__":
    query, names = sys.argv[1], sys.argv[2:]
    with ThreadPoolExecutor(len(names)) as at_once:
        answers = at_once.map(lambda name: _asked(name, query), names)
        print(json.dumps(dict(zip(names, answers, strict=True))))  # noqa: T201 - its answer
