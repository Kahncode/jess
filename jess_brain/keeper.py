"""
Keeps GBrain running on an index built as `jess` wants it (tech §6.2, D135, D137).

The index is disposable: it is built again when it is missing, when another model was picked, when GBrain's release
changed, and when GBrain can't run on it. What it was built with is in a file beside it. While it is built, and
whenever GBrain is down, `jess` searches the words in the files. A brain without a page yet has no index to build.
"""

import json
import shutil
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

from jess_brain.gbrain import GBrain, GBrainError
from jess_brain.jess import Jess, Wanted
from jess_brain.places import Places

# As the Dockerfile pins it: another one builds its own index
RELEASE = "0.60.887.0"
_BUILT = "jess.json"
# How often `jess` is asked for the model
_ASK_SECONDS = 5
# After a failure, each wait twice the last one
_FIRST_WAIT, _LONGEST_WAIT = 5, 300
# GBrain ended this soon: it can't run, rather than having stopped
_SOON_SECONDS = 60
# Failures in a row before the index is taken for the cause, and the container for unhealthy
_TRIES = 3


@dataclass(frozen=True)
class Built:
    """What the index was built with, and GBrain's token to read it."""

    release: str
    model: str | None
    token: str


def _say(message: str) -> None:
    sys.stderr.write(f"brain: {message}\n")
    sys.stderr.flush()


class Keeper:
    def __init__(self, places: Places, jess: Jess, gbrain: GBrain, clock: Callable[[], float] = time.monotonic) -> None:
        self._places, self._jess, self._gbrain, self._clock = places, jess, gbrain, clock
        self._wanted: Wanted | None = None
        self._ask_at = self._try_at = clock()
        self._started_at: float | None = None
        self._failures = 0
        self._serving: Built | None = None

    @property
    def serving(self) -> Built | None:
        """The index GBrain answers from, while it runs."""
        return self._serving if self._gbrain.running else None

    @property
    def healthy(self) -> bool:
        return self._failures < _TRIES

    def step(self) -> None:
        """Once a second: whatever is to be done now."""
        self._notice_the_end()
        now = self._clock()
        if now >= self._ask_at:
            # Kept while `jess` restarts
            self._wanted = self._jess.wanted() or self._wanted
            self._ask_at = now + _ASK_SECONDS
        if now < self._try_at or not self._places.pages.is_dir():
            return
        built = self._built()
        try:
            to_build = self._to_build(built)
            if to_build and self._gbrain.has_pages():
                self._build(built)
            elif built is not None and not self._gbrain.running:
                self._start(built)
            elif to_build:
                # A new brain, with nothing to index: no failure
                self._try_at = now + _ASK_SECONDS
        except (GBrainError, OSError) as error:
            self._failed(f"the index isn't built: {error}")

    def stop(self) -> None:
        self._gbrain.stop()

    def _to_build(self, built: Built | None) -> bool:
        if self._wanted is None:
            return False
        if built is None:
            return True
        # A model that can't be called now would build an index of words: the one there is stays until it can
        return built.model != self._wanted.model and (self._wanted.model is None or self._wanted.ready)

    def _build(self, built: Built | None) -> None:
        wanted = self._wanted
        model = wanted.model if wanted is not None and wanted.ready else None
        size = self._jess.size(model) if model is not None else None
        if model is not None and size is None:
            if built is not None:
                self._failed(f"{model} doesn't answer: the index stays as it is", of_gbrain=False)
                return
            model = None
        _say(f"building the index, {f'with {model}' if model else 'by words alone'}")
        self._gbrain.stop()
        self._serving = None
        self._empty()
        token = self._gbrain.build(model, size)
        made = Built(RELEASE, model, token)
        # Last: without it, the index is built again
        writing = self._places.index / f"{_BUILT}.new"
        writing.write_text(json.dumps(asdict(made)), encoding="utf-8")
        writing.chmod(0o600)
        writing.replace(self._places.index / _BUILT)
        self._start(made)

    def _start(self, built: Built) -> None:
        self._gbrain.start()
        self._serving, self._started_at = built, self._clock()
        _say("GBrain started")

    def _notice_the_end(self) -> None:
        if self._started_at is None:
            return
        ran = self._clock() - self._started_at
        if self._gbrain.running:
            if ran >= _SOON_SECONDS:
                self._failures = 0
            return
        self._started_at, self._serving = None, None
        if ran >= _SOON_SECONDS:
            _say("GBrain stopped: starting it again")
            return
        self._failed("GBrain stopped as soon as it started")
        if self._failures % _TRIES == 0:
            _say("GBrain can't run on this index: building another")
            self._empty()

    def _failed(self, why: str, *, of_gbrain: bool = True) -> None:
        self._failures += of_gbrain
        wait = min(_FIRST_WAIT * 2 ** max(self._failures - 1, 0), _LONGEST_WAIT) if of_gbrain else _LONGEST_WAIT
        self._try_at = self._clock() + wait
        _say(f"{why}. Trying again in {wait} s")

    def _built(self) -> Built | None:
        """None: there is no whole index of this release."""
        try:
            built = Built(**json.loads((self._places.index / _BUILT).read_text(encoding="utf-8")))
        except OSError, ValueError, TypeError:
            return None
        return built if built.release == RELEASE else None

    def _empty(self) -> None:
        """The folder itself is a mount: only what is in it goes."""
        for path in self._places.index.iterdir():
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
