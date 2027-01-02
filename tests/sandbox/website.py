# ruff: noqa: T201, S603 - a CI tool: it runs docker compose and prints what it found
"""
One approved thing on a website, on the real containers: Chromium in the sandbox, through its proxy, to a test site.

    python -m tests.sandbox.website docker compose --env-file <.env> -f deploy/compose.yaml -f tests/sandbox/website.yaml

Jess makes four effects in the `api` container (`website_inside.py`): it sends a form, whose answer is on another host of the site, is led to an address inside a
network by a redirect and by a form, and is stopped. Each opens a new session.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

_INSIDE = (Path(__file__).parent / "website_inside.py").read_text(encoding="utf-8")
_WITHIN_SECONDS = 5
_COUNT = (
    "import pathlib; print(sum(b'chromium' in each.read_bytes() for each in pathlib.Path('/proc').glob('[0-9]*/comm')))"
)
_MEMORY = "print(int(open('/sys/fs/cgroup/memory.current').read()) // 1024**2)"


def main(compose: list[str]) -> int:
    def run(service: str, *command: str) -> str:
        return subprocess.run(
            [*compose, "exec", "-T", service, *command], stdout=subprocess.PIPE, text=True, check=True
        ).stdout

    def browsers() -> int:
        # The kernel keeps 15 letters of a name
        return int(run("sandbox", "python", "-c", _COUNT))

    jess = subprocess.Popen(
        [*compose, "exec", "-T", "api", "python", "-c", _INSIDE],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    with jess:
        assert jess.stdin is not None
        assert jess.stdout is not None
        said: list[dict[str, object]] = []
        waits = False
        # Its log goes to the same place, and says why when it ends early
        while not waits and (line := jess.stdout.readline()):
            waits = line.strip() == "there"
            if line.startswith('{"state"'):
                said.append(json.loads(line))
            elif not waits:
                print(line, end="")
        if not waits:
            print(json.dumps(said, indent=1))
            return 1
        during, memory = browsers(), run("sandbox", "python", "-c", _MEMORY).strip()
        jess.stdin.write("stop\n")
        jess.stdin.flush()
        said += [json.loads(line) for line in jess.stdout if line.startswith('{"state"')]
        start = time.monotonic()
        while (left := browsers()) and time.monotonic() - start < _WITHIN_SECONDS:
            time.sleep(0.2)
    sent = [json.loads(line) for line in run("site", "cat", "/tmp/sent").splitlines()]  # noqa: S108
    print(json.dumps({"said": said, "sent": sent}, indent=1))
    print(f"browser processes: {during}, then {left}; the sandbox holds {memory} MB with one open")
    return 0 if during and not left and _right(said, sent) else 1


def _right(said: list[dict[str, object]], sent: list[dict[str, str]]) -> bool:
    texts = [str(each["pages"]) for each in said]
    return (
        [each["state"] for each in said] == ["done", "failed", "failed", "uncertain"]
        and sent == [{"name": "Ada Example", "when": "Evening"}]
        # Nothing is kept from one session for the next
        and all("Your first visit. Nothing kept" in each for each in texts[:3])
        # Another site's words aren't read, in a frame of its own either
        and not any("Words of another site" in each for each in texts)
        # The addresses inside were refused, and are shown
        and "169.254.169.254:80" in texts[1]
        and "postgres:5432" in texts[2]
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
