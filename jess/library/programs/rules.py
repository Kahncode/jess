"""
The planning rules in the user's own words, in one run of the sandbox: `rules.json` in, `answers.json` out.

Each rule runs in a process of its own, with its own limits, so one that never ends or takes too much is named. It has
no clock, chance or network to answer from (`jess.library.ruling`), and texts have the same order in every process.

Of an error, its type and line are all that is said: its message may quote an event, which is someone else's words.
"""

import json
import os
import resource
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

_RULE = """
import importlib, json, sys, traceback
sys.path[:0] = ["."]
from library.planning import Times
asked = json.load(open("asked.json", encoding="utf-8"))
said = []
try:
    rule = importlib.import_module("library.scripts." + asked["name"])
    for task in asked["tasks"]:
        answer = rule.run(rule.Given.model_validate({**asked["week"], "task": task}))
        said.append(Times.model_validate(rule.Answer.model_validate(answer).model_dump()).model_dump(mode="json"))
except Exception as error:
    lines = [each.lineno for each in traceback.extract_tb(error.__traceback__) if asked["name"] in each.filename]
    sys.exit(type(error).__name__ + (f", line {lines[-1]}" if lines else ""))
json.dump(said, open("said.json", "w", encoding="utf-8"))
"""
_MEMORY = 256 * 1024 * 1024
_MOST_SAID = 8 * 1024 * 1024
_ERROR_LENGTH = 100


def _limit() -> None:
    resource.setrlimit(resource.RLIMIT_DATA, (_MEMORY, _MEMORY))


def _answers(asked: dict[str, Any], seconds: float) -> tuple[list[Any] | None, str]:
    """What the rule says of each task, or why it says nothing."""
    said = Path("said.json")
    said.unlink(missing_ok=True)
    Path("asked.json").write_text(json.dumps(asked), encoding="utf-8")
    environment = {"PYTHONHASHSEED": "0", "PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8", "TZ": "UTC"}
    with (
        Path("errors.txt").open("wb") as errors,
        subprocess.Popen(
            [sys.executable, "-B", "-P", "-s", "-c", _RULE],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=errors,
            start_new_session=True,
            preexec_fn=_limit,  # noqa: PLW1509 - this process has one thread
        ) as rule,
    ):
        try:
            code = rule.wait(seconds)
        except subprocess.TimeoutExpired:
            os.killpg(rule.pid, signal.SIGKILL)
            return None, "time"
    if code != 0:
        why = Path("errors.txt").read_text(encoding="utf-8", errors="replace").strip()
        return None, "memory" if "MemoryError" in why else why[-_ERROR_LENGTH:] or f"exit code {code}"
    if not said.is_file() or said.stat().st_size > _MOST_SAID:
        return None, "too much, or nothing"
    return json.loads(said.read_text(encoding="utf-8")), ""


def main() -> None:
    asked = json.loads(Path("rules.json").read_text(encoding="utf-8"))
    answers: list[Any] = []
    why = ""
    for each in asked["rules"]:
        said, why = _answers(each, asked["seconds"])
        if said is None:
            break
        answers.append(said)
    # The rule after the last answer is the one that failed, when there is a `why`
    result = json.dumps({"answers": answers, "why": why})
    Path("answers.json").write_text(result, encoding="utf-8")


if __name__ == "__main__":
    main()
