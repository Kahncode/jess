"""The doctor's output: lines for people, or JSON for the updater, which compares runs by result id."""

import json

from jess_host.doctor.core import Result, Status

# Bumped when the JSON's shape changes, so the updater can compare runs of different versions safely
JSON_VERSION = 1
_LABELS = {Status.PASS: "PASS", Status.WARNING: "WARN", Status.FAILURE: "FAIL"}


def render_text(results: list[Result]) -> str:
    lines: list[str] = []
    for result in results:
        lines.append(f"{_LABELS[result.status]}  {result.id}: {result.message}")
        if result.fix and result.status is not Status.PASS:
            lines.append(f"      fix: {result.fix}")
    failures = sum(result.status is Status.FAILURE for result in results)
    warnings = sum(result.status is Status.WARNING for result in results)
    lines.append(f"{failures} failure(s), {warnings} warning(s), {len(results) - failures - warnings} passed.")
    return "\n".join(lines)


def render_json(results: list[Result], group: str) -> str:
    return json.dumps(
        {
            "version": JSON_VERSION,
            "group": group,
            "ok": not any(result.status is Status.FAILURE for result in results),
            "results": [
                {
                    "id": result.id,
                    "status": result.status.value,
                    "message": result.message,
                    "fix": result.fix,
                    # False: the check couldn't be made, which counts as a failure
                    "made": result.stopped_by is None,
                }
                for result in results
            ],
        },
        indent=2,
    )
