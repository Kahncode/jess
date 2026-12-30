"""The shipped start of `home-exit` (tech §5.5), with a stand-in for Tailscale that forwards for real."""

import json
import os
import signal
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.fake_tailscale import HOME, TAGGED, UNTAGGED, HomeExitContainer, home_exit


@pytest.fixture
def home(tmp_path: Path) -> Iterator[HomeExitContainer]:
    with home_exit(tmp_path / "home") as container:
        yield container


def state(home: HomeExitContainer) -> str:
    return json.loads((home.desk / "status.json").read_text(encoding="utf-8"))["BackendState"]


def test_a_key_without_the_tag_leaves_and_no_key_is_kept_anywhere(home: HomeExitContainer) -> None:
    problem, key = home.desk / "problem", home.desk / "key"
    for given, said in (("tskey-auth-expired", "key_refused"), (UNTAGGED, "key_untagged")):
        home.give("key", given)
        home.until(lambda: not key.exists())
        assert (problem.read_text(encoding="utf-8").strip(), state(home)) == (said, "NeedsLogin")
    home.give("key", TAGGED)
    home.until(lambda: not key.exists())
    assert (problem.exists(), state(home)) == (False, "Running")

    written = [path.read_text(encoding="utf-8") for path in home.folder.rglob("*") if path.is_file()]
    assert written
    assert not [each for each in written if "tskey-auth" in each]


@pytest.mark.parametrize(("given", "said"), [("tskey-auth-expired", "key_refused"), (UNTAGGED, "key_untagged")])
def test_another_key_is_tried_out_of_the_tailnet_it_was_in(home: HomeExitContainer, given: str, said: str) -> None:
    key = home.desk / "key"
    home.choose()
    home.until(home.door_is_open)
    home.give("key", given)
    home.until(lambda: not key.exists())
    assert ((home.desk / "problem").read_text(encoding="utf-8").strip(), state(home)) == (said, "NeedsLogin")
    home.until(lambda: not home.door_is_open())

    home.give("key", TAGGED)
    home.until(lambda: not key.exists())
    # A new device: the computer is to be chosen again
    assert (state(home), (home.desk / "answered").exists()) == ("Running", False)


def test_a_tailnet_it_can_t_leave_is_forgotten_before_the_new_key_is_tried(tmp_path: Path) -> None:
    with home_exit(tmp_path / "home") as home:
        home.choose()
    home.tailnet(lets_go=False)
    with home.running() as process:
        home.give("key", TAGGED)
        assert process.wait(15) == 1
    assert (home.desk / "key").exists()
    with home.running():
        home.until(lambda: not (home.desk / "key").exists())
        assert (state(home), (home.desk / "answered").exists()) == ("Running", False)


def test_the_door_is_open_only_while_the_computer_answers(home: HomeExitContainer) -> None:
    """Behind it, Tailscale goes out from this server when it has no computer to go through."""
    answered = home.desk / "answered"
    home.give("key", TAGGED)
    home.until(lambda: not (home.desk / "key").exists())
    assert (home.door_is_open(), answered.exists()) == (False, False)
    home.give("choice", HOME)
    home.until(answered.exists)
    home.until(home.door_is_open)

    for change in ({"computer_on": False}, {"allowed": False}):
        home.tailnet(**change)
        home.until(lambda: not answered.exists())
        home.until(lambda: not home.door_is_open())
        home.tailnet(**dict.fromkeys(change, True))
        home.until(answered.exists)


def test_the_computer_answers_only_once_the_door_listens(home: HomeExitContainer) -> None:
    home.tailnet(door_takes=1)
    home.choose()
    # At the first try: `secrets` says that the route is on as soon as `answered` is there
    socket.create_connection((home.door, 1055), timeout=5).close()
    assert home.forwarded() == []


def test_a_door_that_can_t_listen_is_said_and_tried_again(home: HomeExitContainer) -> None:
    answered = home.desk / "answered"
    with socket.socket() as taken:
        # Its port is held by another, which doesn't listen: `nc` ends
        taken.bind((home.door, 1055))
        home.give("key", TAGGED)
        home.until(lambda: not (home.desk / "key").exists())
        home.give("choice", HOME)
        home.until(lambda: "the door didn't open" in home.log())
        assert not answered.exists()
    home.until(answered.exists)


def test_a_door_too_slow_to_listen_is_closed(home: HomeExitContainer) -> None:
    home.tailnet(door_takes=60)
    home.give("key", TAGGED)
    home.until(lambda: not (home.desk / "key").exists())
    home.give("choice", HOME)
    home.until(lambda: "the door didn't open" in home.log())
    assert not (home.desk / "answered").exists()
    assert not [path for path in Path("/proc").glob("[0-9]*") if _runs(path, "fake.py", "-lk", home.door)]


def test_it_starts_again_without_a_key_and_stops_with_tailscale(tmp_path: Path) -> None:
    with home_exit(tmp_path / "home") as home:
        home.choose()
    assert not (home.desk / "answered").exists()
    with home.running() as process:
        home.until((home.desk / "answered").exists)
        # Docker starts it again
        (daemon,) = [
            int(path.name)
            for path in Path("/proc").glob("[0-9]*")
            if _runs(path, "tailscaled", str(home.folder / "state"))
        ]
        os.kill(daemon, signal.SIGKILL)
        assert process.wait(15) == 1
    assert not (home.desk / "answered").exists()


def _runs(process: Path, *words: str) -> bool:
    try:
        command = (process / "cmdline").read_bytes().decode()
    except OSError:
        return False
    return all(word in command for word in words) and "set -eu" not in command
