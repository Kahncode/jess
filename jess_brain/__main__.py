"""`python3 -m jess_brain`: keep GBrain running. `python3 -m jess_brain healthcheck`: exit 0 while it is healthy."""

import signal
import sys
import threading
import urllib.request
from collections.abc import Sequence

from jess_brain.door import Door
from jess_brain.gbrain import GBrain
from jess_brain.jess import Jess
from jess_brain.keeper import Keeper
from jess_brain.places import Places

_STEP_SECONDS = 1
_CHECK_SECONDS = 3


def serve(places: Places, stopping: threading.Event) -> None:
    keeper = Keeper(places, Jess(places), GBrain(places))
    door = Door(places, keeper)
    threading.Thread(target=door.serve_forever, daemon=True).start()
    try:
        while not stopping.is_set():
            keeper.step()
            stopping.wait(_STEP_SECONDS)
    finally:
        # Also when a step raised: the container then ends, and Docker starts it again
        door.shutdown()
        door.server_close()
        keeper.stop()


def healthy(places: Places) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{places.door_port}/health", timeout=_CHECK_SECONDS):
            return True
    except OSError:
        return False


def main(argv: Sequence[str]) -> int:
    places = Places()
    if list(argv) == ["healthcheck"]:
        return 0 if healthy(places) else 1
    stopping = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stopping.set())
    serve(places, stopping)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
