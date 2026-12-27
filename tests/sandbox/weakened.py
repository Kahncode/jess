# ruff: noqa: T201, S603 - a CI tool: it runs docker compose and prints what it found
"""
The `sandbox` container with each of its settings weakened in turn: it refuses to start, and names the setting.

    python -m tests.sandbox.weakened docker compose --env-file <.env> -f deploy/compose.yaml

Started as it is, it must not refuse: otherwise a refusal below would prove nothing. AppArmor's are tried where the
server has it.
"""

import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

_SECCOMP, _APPARMOR = "seccomp=./sandbox/seccomp.json", "apparmor=jess-sandbox"
_SECURITY = ("no-new-privileges:true", _SECCOMP, _APPARMOR, "systempaths=unconfined")
_APPARMOR_ON = Path("/sys/module/apparmor/parameters/enabled")


def _with(*security: str) -> dict[str, Any]:
    return {"security_opt": list(security)}


def _without(option: str, *instead: str) -> dict[str, Any]:
    return _with(*(each for each in _SECURITY if each != option), *instead)


# By name: the setting it must name, and what is changed
WEAKENED: dict[str, tuple[str, dict[str, Any]]] = {
    "as root": ("user", {"user": "0:0"}),
    "a capability": ("capabilities", {"cap_add": ["NET_RAW"]}),
    "a root that can be written": ("read-only root", {"read_only": False}),
    "new privileges": ("no-new-privileges", _without(_SECURITY[0])),
    "no seccomp": ("seccomp", _without(_SECCOMP, "seccomp=unconfined")),
    "Docker's own seccomp": ("namespaces", _without(_SECCOMP)),
    "Docker's covered /proc": ("namespaces", _without("systempaths=unconfined")),
    "no limit on processes": ("limits", {"deploy": {"resources": {"limits": {"cpus": "2.0", "memory": "2G"}}}}),
    "no limit on memory": ("limits", {"deploy": {"resources": {"limits": {"cpus": "2.0", "pids": 1024}}}}),
    "no limit on the processor": ("limits", {"deploy": {"resources": {"limits": {"memory": "2G", "pids": 1024}}}}),
    "memory without a size": ("tmpfs", {"tmpfs": ["/tmp"]}),  # noqa: S108
    "a folder of the server": ("mounts", {"volumes": ["/usr/share:/srv/jess/data:ro"]}),
}
APPARMOR = {
    "no AppArmor": ("apparmor", _without(_APPARMOR, "apparmor=unconfined")),
    "Docker's own AppArmor profile": ("apparmor", _without(_APPARMOR)),
}
# Compose adds a list to the one it overrides, unless told otherwise
_REPLACED = ("security_opt", "deploy", "tmpfs")


def _override(changes: dict[str, Any]) -> str:
    lines = ["services:", "  sandbox:"]
    lines += [f"    {key}:{' !override' * (key in _REPLACED)} {json.dumps(value)}" for key, value in changes.items()]
    return "\n".join(lines) + "\n"


def refusal(compose: list[str], changes: dict[str, Any], folder: Path, name: str, *command: str) -> tuple[int, str]:
    file = folder / f"{name.replace('/', ' ')}.yaml"
    file.write_text(_override(changes), encoding="utf-8")
    run = [*compose, "-f", str(file), "run", "--rm", "--no-deps", "--no-TTY", "sandbox", *command]
    try:
        ended = subprocess.run(run, capture_output=True, text=True, timeout=100, check=False)
    except subprocess.TimeoutExpired:
        return 0, "it started"
    return ended.returncode, ended.stdout + ended.stderr


def main(compose: list[str]) -> int:
    on = _APPARMOR_ON.exists() and _APPARMOR_ON.read_text(encoding="utf-8").strip() == "Y"
    cases = WEAKENED | (APPARMOR if on else {})
    wrong = 0
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(max_workers=4) as several:
        whole = several.submit(refusal, compose, {"init": False}, Path(folder), "as it is", "check")
        tried = {name: several.submit(refusal, compose, case[1], Path(folder), name) for name, case in cases.items()}
        code, said = whole.result()
        print(f"{'ok ' if code == 0 else 'BAD'} as it is: {said.strip().splitlines()[-1:]}")
        wrong += code != 0
        for name, result in tried.items():
            code, said = result.result()
            refused = code != 0 and f"weaker setting: {cases[name][0]}:" in said
            print(f"{'ok ' if refused else 'BAD'} {name}: {said.strip() if not refused else cases[name][0]}")
            wrong += not refused
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
