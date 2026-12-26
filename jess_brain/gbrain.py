"""
GBrain's commands, and the settings it runs with. Of GBrain, only its search is used: no skill, job or upkeep of its own.

`--db-only` and `GBRAIN_NOTIFIER_CLASSIC_SOURCES` make it read the pages without claiming their folder, in which it
would write a file otherwise: `data/` is read-only here (docs/research/gbrain-trial.md).
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

from jess_brain.places import Places

SOURCE = "brain"
_COMMAND_SECONDS = 300
_GIT_SECONDS = 30
# Less than Docker waits before it kills the container
_STOP_SECONDS = 8
_TOKEN = re.compile(r"\bgbrain_[0-9a-f]{64}\b")
_SETTINGS = {
    # Each commit is read as it comes
    "sync.on_commit": "true",
    # What it would do by itself, unasked
    "self_upgrade.mode": "off",
    "maintenance.auto": "false",
    # A line for agents inside each passage
    "search.evidence_date_header": "false",
}


class GBrainError(Exception):
    """One of its commands failed."""


class GBrain:
    def __init__(self, places: Places) -> None:
        self._places = places
        self._serving: subprocess.Popen[bytes] | None = None

    def has_pages(self) -> bool:
        """Whether a commit holds a file of the pages' folder: GBrain refuses to register it before."""
        self._prepare_home()
        try:
            listed = subprocess.run(  # noqa: S603 - git, with our own arguments and no shell
                ["git", "-C", str(self._places.pages), "ls-tree", "HEAD", "--", "."],  # noqa: S607 - on the PATH we give
                env=self._environment(),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=_GIT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            msg = f"git: {error}"
            raise GBrainError(msg) from error
        # It fails when there is no repository or commit yet
        return listed.returncode == 0 and bool(listed.stdout)

    def build(self, model: str | None, size: int | None) -> str:
        """Make its database, which must not exist, and register the pages. Returns the token that reads it."""
        embeddings = (
            ["--no-embedding"]
            if model is None
            else ["--embedding-model", f"litellm:{model}", "--embedding-dimensions", str(size), "--skip-embed-check"]
        )
        self._run("init", "--pglite", "--non-interactive", "--db-only", "--json", *embeddings)
        self._run("sources", "add", SOURCE, "--path", str(self._places.pages), "--json")
        for name, value in _SETTINGS.items():
            self._run("config", "set", name, value)
        said = self._run("auth", "create", "jess", "--scopes", "read", "--sources", SOURCE)
        if (token := _TOKEN.search(said)) is None:
            msg = "auth create gave no token"
            raise GBrainError(msg)
        return token[0]

    def start(self) -> None:
        port = str(self._places.gbrain_port)
        options = ["--http", "--bind", "127.0.0.1", "--port", port, "--surface", "core", "--suppress-bootstrap-token"]
        command = [*self._places.command, "serve", *options]
        self._prepare_home()
        self._serving = subprocess.Popen(command, env=self._environment(), stdin=subprocess.DEVNULL, stdout=sys.stderr)  # noqa: S603

    @property
    def running(self) -> bool:
        return self._serving is not None and self._serving.poll() is None

    def stop(self) -> None:
        if (serving := self._serving) is None:
            return
        self._serving = None
        serving.terminate()
        try:
            serving.wait(_STOP_SECONDS)
        except subprocess.TimeoutExpired:
            serving.kill()
            serving.wait()

    def _run(self, *arguments: str) -> str:
        self._prepare_home()
        try:
            done = subprocess.run(  # noqa: S603 - its own command, with our arguments
                [*self._places.command, *arguments],
                env=self._environment(),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=_COMMAND_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            msg = f"{arguments[0]}: {error}"
            raise GBrainError(msg) from error
        if done.returncode != 0:
            last = _TOKEN.sub("…", (done.stderr or done.stdout).strip())[-500:]
            msg = f"{arguments[0]} ended with {done.returncode}: {last}"
            raise GBrainError(msg)
        return done.stdout

    def _prepare_home(self) -> None:
        self._places.home.mkdir(parents=True, exist_ok=True)
        # The pages are read as they are, whoever owns their folder on the server
        (self._places.home / ".gitconfig").write_text("[safe]\n\tdirectory = *\n", encoding="utf-8")

    def _environment(self) -> dict[str, str]:
        """All of it, and nothing of the container's own. The token is in GBrain's process alone."""
        bun = shutil.which(self._places.command[0])
        folders = [str(Path(bun).parent)] if bun else []
        return {
            "PATH": ":".join([*folders, "/usr/local/bin", "/usr/bin", "/bin"]),
            "HOME": str(self._places.home),
            "GBRAIN_HOME": str(self._places.index),
            "GBRAIN_NOTIFIER_CLASSIC_SOURCES": SOURCE,
            "GBRAIN_INIT_SKIP_FIRST_RUN": "1",
            "GBRAIN_SKIP_STARTUP_HOOKS": "1",
            "GBRAIN_TELEMETRY": "off",
            "LITELLM_BASE_URL": f"{self._places.jess}/v1",
            "LITELLM_API_KEY": self._places.token(),
        }
