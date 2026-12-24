"""`jess go-back` on a fake server: going back, undoing it, each failure, and a kill at every call (tech §2.8)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from go_back_fakes import DAY, HOUR, NOW, Server
from jess_host.go_back.request import FILE
from jess_host.update.state import timestamp
from update_fakes import KilledError

FIRST, SECOND = "01900000-0000-7000-8000-000000000001", "01900000-0000-7000-8000-000000000002"
NOW_STATE = ("tasks of now", "files of now", "the keys of now")
THEN = datetime.fromtimestamp(NOW - HOUR, UTC).isoformat()
# The tasks and the files of then, and the passkeys and the inventory of now, as the vault has them
THEN_STATE = ("tasks of then", f"files of {THEN}", "the keys of now")


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server.with_a_week(tmp_path / "srv jess é")


def assert_running(server: Server) -> None:
    assert (server.instance.running, server.instance.database["pause"]) == ("0.1.0", "none")
    assert not (server.root / "updates" / "going-back").exists() or not list(
        (server.root / "updates" / "going-back").iterdir()
    )
    assert not (server.root / FILE).exists()


def left(server: Server) -> list[str]:
    folder = server.root / "updates" / "left"
    return sorted(path.name for path in folder.iterdir()) if folder.exists() else []


def test_an_hour_ago_brings_back_the_tasks_and_the_files_and_keeps_the_secrets(server: Server) -> None:
    server.confirm(FIRST, hours_ago=1)

    assert server.run() == 0

    assert server.state() == THEN_STATE
    assert_running(server)
    assert server.backups.started_from == ["night-0"]
    [told] = server.backups.told
    assert (told["outcome"], told["at"], told["undo_until"]) == ("done", told["at"], timestamp(NOW + 7 * DAY))
    # Going back again to a moment after this one starts from here
    assert "full_backup" in [name for name, _ in server.instance.trace]
    assert server.run() == 0  # the approval works once
    assert len(server.backups.told) == 1


def test_going_back_is_undone_with_all_that_was_left(server: Server) -> None:
    server.confirm(FIRST, hours_ago=1)
    server.run()
    server.confirm(SECOND, undoes=FIRST)

    assert server.run() == 0

    assert server.state() == NOW_STATE
    assert_running(server)
    assert left(server) == []
    assert [told["action"] for told in server.backups.told] == ["go_back", "undo"]


def test_what_was_left_goes_after_7_days_and_can_no_longer_be_undone(server: Server) -> None:
    server.confirm(FIRST, hours_ago=1)
    server.run()
    server.instance.clock += 7 * DAY - 60
    server.run()
    assert left(server) == [FIRST]

    server.instance.clock += 120
    server.confirm(SECOND, undoes=FIRST)

    assert server.run() == 1
    assert (left(server), server.state()) == ([], THEN_STATE)
    assert server.backups.told[-1]["outcome"] == "failed"


def test_an_older_moment_comes_from_the_bucket(server: Server) -> None:
    server.confirm(FIRST, hours_ago=20 * 24)

    assert server.run() == 0

    assert server.backups.started_from == ["old"]
    assert server.state()[0] == "tasks of a month ago"
    assert_running(server)


@pytest.mark.parametrize("broken", ["save_changes", "restore", "drain", "dump_kept", "save_files"])
def test_a_failure_before_jess_stops_changes_nothing(server: Server, broken: str) -> None:
    server.instance.fail[broken] = "no space left"
    server.confirm(FIRST, hours_ago=1)

    assert server.run() == 1

    assert server.state() == NOW_STATE
    assert_running(server)
    assert "stop" not in [name for name, _ in server.instance.trace]
    [told] = server.backups.told
    assert (told["outcome"], told["reason"], told["undo_until"]) == ("failed", "no space left", None)


@pytest.mark.parametrize("undoing", [False, True])
@pytest.mark.parametrize("broken", ["files_back_to", "start_database", "load_kept"])
def test_a_failure_once_stopped_returns_to_what_was_left(server: Server, broken: str, *, undoing: bool) -> None:
    before = NOW_STATE
    if undoing:
        server.confirm(FIRST, hours_ago=1)
        server.run()
        before = THEN_STATE
        # What an undo calls instead
        broken = {"files_back_to": "start_database"}.get(broken, broken)
        server.confirm(SECOND, undoes=FIRST)
    else:
        server.confirm(FIRST, hours_ago=1)
    server.instance.fail[broken] = "the disk failed"

    assert server.run() == 1

    assert server.state() == before
    assert_running(server)
    assert server.backups.told[-1]["reason"] == "the disk failed"
    assert left(server) == ([FIRST] if undoing else [])


@pytest.mark.parametrize("undoing", [False, True])
def test_killed_at_any_call_it_ends_whole_at_the_next_start(tmp_path: Path, *, undoing: bool) -> None:
    """Either as it was or as it was asked: never between, never paused, never without a database, and Jess is told."""
    outcomes = set()
    for call in range(1, 100):
        server = Server.with_a_week(tmp_path / f"srv é {call}")
        if undoing:
            server.confirm(FIRST, hours_ago=1)
            server.run()
        there = server.state()
        wanted = NOW_STATE if undoing else THEN_STATE
        server.confirm(SECOND, hours_ago=None if undoing else 1, undoes=FIRST if undoing else None)
        server.instance.kill_at = server.instance.calls + call
        try:
            server.run()
        except KilledError:
            pass
        else:
            break
        server.instance.kill_at = None
        server.run()

        assert server.state() in {there, wanted}, call
        assert_running(server)
        last = server.backups.told[-1]
        assert last["outcome"] == ("done" if server.state() == wanted else "failed"), call
        outcomes.add(last["outcome"])
    assert outcomes == {"done", "failed"}


@pytest.mark.parametrize(
    "approval",
    [
        "not json",
        json.dumps({"format": 1, "id": "../../etc", "change": {"action": "undo", "undoes": FIRST}}),
        json.dumps({"format": 1, "id": FIRST, "change": {"action": "go_back", "at": "2027-01-01T00:00:00"}}),
    ],
)
def test_what_is_no_approval_does_nothing_and_is_taken_away(server: Server, approval: str) -> None:
    server.write_approval(approval)

    assert server.run() == 1

    assert server.state() == NOW_STATE
    assert_running(server)
    assert server.instance.calls == 0


@pytest.mark.parametrize("age", [16 * 60, -120])
def test_an_approval_that_is_not_fresh_does_nothing(server: Server, age: float) -> None:
    server.confirm(FIRST, hours_ago=1, age=age)

    assert server.run() == 1

    assert (server.state(), server.backups.told[0]["outcome"]) == (NOW_STATE, "failed")
    assert "drain" not in [name for name, _ in server.instance.trace]


def test_an_approval_is_never_read_through_a_link(server: Server, tmp_path: Path) -> None:
    server.confirm(FIRST, hours_ago=1)
    elsewhere = tmp_path / "elsewhere.json"
    (server.root / FILE).rename(elsewhere)
    (server.root / FILE).symlink_to(elsewhere)

    assert server.run() == 1
    assert server.state() == NOW_STATE


def test_a_result_jess_missed_is_told_at_the_next_run(server: Server) -> None:
    server.backups.deaf = True
    server.confirm(FIRST, hours_ago=1)
    server.run()
    server.backups.deaf = False

    server.run()

    assert [told["id"] for told in server.backups.told] == [FIRST]
