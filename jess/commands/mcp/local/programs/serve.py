"""
Starts an MCP server in its run of the sandbox, and passes its lines on: Jess is at the other end of JESS_CHANNEL.

`start.json` says what to start: never a key, only the names of the variables its placeholders go to. The server gets
the run's own few variables and those its configuration names, and starts in its folder, `home`, which Jess keeps. An
empty line from Jess ends it; so does its own end.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
from importlib.metadata import distributions
from pathlib import Path

_FEW_SECONDS = 5
# What the sandbox gives every run, which is Jess's own and no variable of the server's
_NOT_ITS_OWN = ("JESS_", "GIT_")
_NOT_FOUND = 127


def _started_with(asked: dict, work: Path) -> list[str]:
    """The command. The one program it has, when none has the name."""
    there = work / "packages"
    if asked["ecosystem"] == "python":
        # Only those of the package itself: what it needs has programs too
        own = next(each for each in distributions(path=[str(there)]) if _same(each.name, asked["package"]))
        programs = {each.name: each.value for each in own.entry_points if each.group == "console_scripts"}
        module, _, function = _picked(programs, asked).partition(":")
        code = f"import sys; sys.argv[0] = {asked['package']!r}; from {module} import {function.split('.')[0]}; sys.exit({function}())"
        return [sys.executable, "-P", "-c", code]
    folder = there / "node_modules" / asked["package"]
    said = json.loads((folder / "package.json").read_text(encoding="utf-8"))
    programs = said.get("bin") or {}
    if isinstance(programs, str):
        programs = {said["name"].rpartition("/")[2]: programs}
    node = shutil.which("node")
    if node is None:
        sys.exit(_NOT_FOUND)
    return [node, str(folder / _picked(programs, asked))]


def _picked(programs: dict[str, str], asked: dict) -> str:
    wanted = asked["program"] or asked["package"].rpartition("/")[2]
    if wanted in programs:
        return programs[wanted]
    if len(programs) != 1 or asked["program"]:
        sys.exit(_NOT_FOUND)
    return next(iter(programs.values()))


def _same(one: str, other: str) -> bool:
    return one.lower().replace("_", "-").replace(".", "-") == other.lower().replace("_", "-").replace(".", "-")


def _environment(asked: dict, work: Path) -> dict[str, str]:
    given = {name: value for name, value in os.environ.items() if not name.startswith(_NOT_ITS_OWN)}
    keys = {name: os.environ[there] for name, there in asked["keys"].items()}
    ours = {"HOME": str(work / "home"), "PYTHONPATH": str(work / "packages")}
    if asked["ecosystem"] == "node":
        # Node takes the proxy and its authority only when told, and would size itself by the server's memory
        ours = {"HOME": ours["HOME"], "NODE_USE_ENV_PROXY": "1", "NODE_OPTIONS": "--max-old-space-size=700"}
        if trusted := os.environ.get("SSL_CERT_FILE"):
            ours["NODE_EXTRA_CA_CERTS"] = trusted
    # The run's own come last: a path or a proxy of your computer means nothing here
    return asked["variables"] | keys | given | ours


def _pass_on(server: subprocess.Popen[bytes], channel: socket.socket) -> None:
    assert server.stdout is not None  # noqa: S101 - piped
    for line in server.stdout:
        if line.strip():
            channel.sendall(line.rstrip(b"\r\n") + b"\n")


def _listen(server: subprocess.Popen[bytes], channel: socket.socket) -> None:
    """Until Jess says that it is over: its input then closes, which is how such a server is told to end."""
    assert server.stdin is not None  # noqa: S101 - piped
    try:
        with channel.makefile("rb") as lines:
            for line in lines:
                if not line.strip():
                    break
                server.stdin.write(line)
                server.stdin.flush()
        server.stdin.close()
    except OSError, ValueError:
        pass  # it ended meanwhile
    try:
        server.wait(_FEW_SECONDS)
    except subprocess.TimeoutExpired:
        server.kill()


def main() -> int:
    work = Path.cwd()
    asked = json.loads((work / "start.json").read_text(encoding="utf-8"))
    (work / "home").mkdir(exist_ok=True)
    command = [*_started_with(asked, work), *asked["arguments"]]
    with (
        socket.socket(fileno=int(os.environ["JESS_CHANNEL"])) as channel,
        subprocess.Popen(
            command, cwd=work / "home", env=_environment(asked, work), stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as server,
    ):
        threading.Thread(target=_listen, args=(server, channel), daemon=True).start()
        _pass_on(server, channel)
        code = server.wait()
    # Neither goes back
    shutil.rmtree(work / "packages", ignore_errors=True)
    (work / "start.json").unlink()
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    # Its thread may still wait for a line
    ended = main()
    sys.stdout.flush()
    os._exit(ended)
