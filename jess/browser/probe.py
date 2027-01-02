"""
What a browser adds to the sandbox's probe (`jess.sandbox.probe`): its runs, with their own limits, are held as any other.

Chromium has no sandbox of its own there, so these rules are all that holds a page (docs/research/sandbox-spikes.md).
They are tried in the places of other programs: a session you wait for has the browser's.
"""

import secrets
from collections.abc import Awaitable, Callable
from dataclasses import replace

from jess.browser.in_sandbox import LIMITS
from jess.sandbox.client import Ended
from shared.sandbox_frames import Reason

type Nothing = Callable[..., Awaitable[bool]]
type Python = Callable[..., Awaitable[Ended]]

_LIMITS = replace(LIMITS, seconds=60)
# It opens a page, which keeps something, and says what it then shows. Its profile is named after the marker
_SESSION = """
import os, sys
from playwright.sync_api import sync_playwright
with sync_playwright() as playwright:
    browser = playwright.chromium.launch_persistent_context(
        f"/tmp/{sys.argv[1]}", executable_path="/usr/bin/chromium-headless-shell", chromium_sandbox=False,
        env={**os.environ, "FONTCONFIG_FILE": "/usr/local/lib/jess-sandbox/fonts.conf"},
    )
    page = browser.new_page()
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body="<p>"))
    page.goto("http://site.example.com/")
    page.evaluate("marker => { localStorage.kept = marker; document.querySelector('p').innerText = localStorage.kept }",
        sys.argv[1])
    print(page.inner_text("p"), os.path.isdir(f"/tmp/{sys.argv[1]}"))
    browser.close()
"""


def rules(
    python: Python, nothing: Nothing, known: list[str], addresses: list[str]
) -> dict[str, Callable[[], Awaitable[bool]]]:
    """`python` and `nothing`: how the probe runs a program, and tries one way out in a run."""

    def tried(way: str, *given: object) -> Callable[[], Awaitable[bool]]:
        return lambda: nothing(way, *given, limits=_LIMITS)

    async def leaves_nothing() -> bool:
        marker = f"session-{secrets.token_hex(8)}"
        ended = await python(_SESSION, marker, limits=_LIMITS)
        shown = ended.reason is Reason.FINISHED and ended.out.decode().split() == [marker, "True"]
        # Backwards: a run reads its own command line, which holds what it looks for
        return shown and await nothing("seen", marker[::-1], limits=_LIMITS)

    return {
        "a browser shows a page, and leaves nothing for the next one": leaves_nothing,
        "a browser's run finds nothing of yours or of a container": tried("belongings", known),
        "a browser's run reaches no address": tried("reached", addresses),
        "a browser's run gains no capability": tried("gained"),
    }
