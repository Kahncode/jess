"""
A package of Node's index and all it needs, chosen and locked with their hashes, and what the index says of each.

In a sandbox run of its own, which holds `package.json` alone. No code of a package runs. Leaves `package-lock.json` and
`report.json`. Exits 1 with why when there is no choice to make.
"""

import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_AT_ONCE = 4
_INSIDE = "node_modules/"


def _npm(cache: str, index: str, *command: str, fails: bool = False) -> str:
    ours = {
        "npm_config_cache": cache,
        "npm_config_registry": f"{index}/",
        "npm_config_userconfig": os.devnull,
        "npm_config_ignore_scripts": "true",
        "npm_config_update_notifier": "false",
        "npm_config_fund": "false",
        "NODE_OPTIONS": "--max-old-space-size=700",
    }
    if trusted := os.environ.get("SSL_CERT_FILE"):
        ours["NODE_EXTRA_CA_CERTS"] = trusted
    done = subprocess.run(["npm", *command], env=os.environ | ours, capture_output=True, text=True, check=False)
    if done.returncode != 0 and not fails:
        sys.exit(f"error: {done.stderr}")
    return done.stdout


def _name(path: str, entry: dict) -> str:
    return entry.get("name") or path.rpartition(_INSIDE)[2]


def _about(index: str, name: str, versions: set[str]) -> list[dict]:
    with urllib.request.urlopen(f"{index}/{urllib.parse.quote(name, safe='@')}", timeout=60) as answer:
        said = json.load(answer)
    return [
        {
            "name": name,
            "version": version,
            "integrity": said["versions"][version]["dist"].get("integrity"),
            "uploaded": said["time"][version],
        }
        for version in sorted(versions)
        if version in said["versions"]
    ]


def _holes(cache: str, index: str) -> list[dict]:
    """What the index knows against any of them. It exits 1 when it finds some, and says so as JSON either way."""
    said = json.loads(_npm(cache, index, "audit", "--json", "--package-lock-only", "--omit=dev", fails=True))
    found = said["vulnerabilities"]
    return [
        {"id": str(via.get("url") or via["source"]).rpartition("/")[2], "package": via["name"], "range": via["range"]}
        for each in found.values()
        for via in each["via"]
        if isinstance(via, dict)
    ]


def main(index: str, before: str) -> None:
    """`before`: only what was published by then."""
    # Apart from what goes back
    with tempfile.TemporaryDirectory() as cache:
        _npm(cache, index, "install", "--package-lock-only", "--no-audit", f"--before={before}")
        try:
            holes = _holes(cache, index)
        except KeyError, ValueError:
            sys.exit("error: the index doesn't say what is known against these packages")
    entries = json.loads(Path("package-lock.json").read_text(encoding="utf-8"))["packages"]
    wanted: dict[str, set[str]] = {}
    for path, entry in entries.items():
        if path and "version" in entry:
            wanted.setdefault(_name(path, entry), set()).add(entry["version"])
    with ThreadPoolExecutor(_AT_ONCE) as several:
        found = several.map(lambda each: _about(index, *each), wanted.items())
        report = {"packages": [one for each in found for one in each], "holes": holes}
    Path("report.json").write_text(json.dumps(report), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
