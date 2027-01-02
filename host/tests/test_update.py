"""`jess update` on a fake instance: each step, each failure, and an interruption at every call."""

import json
from pathlib import Path

import pytest
from fake_releases import NOT_MADE
from jess_host.update.context import Context, updates_folder
from jess_host.update.flow import update
from jess_host.update.pause import DRAIN_TIMEOUT_SECONDS
from jess_host.update.state import Phase, Store
from jess_host.update.status import render
from update_fakes import FakeInstance, Image, KilledError

DATA = ["an item"]
# A folder more than the running release's layout, and another mode for one it has
NEW_LAYOUT = {"data": 0o2750, "vault": 0o700}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "srv jess é"


def fake(root: Path, *images: Image, current: str = "0.1.0", **options: object) -> FakeInstance:
    registry = {image.version: image for image in (Image(current), *images)}
    return FakeInstance(root, registry, current, **options)  # type: ignore[arg-type]


def run(instance: FakeInstance, *, retry_rollback: bool = False) -> int:
    store = Store(updates_folder(instance.root), instance.root / "status.json")
    return update(Context.open(instance, store), retry_rollback=retry_rollback)


def status(root: Path) -> dict[str, object]:
    return json.loads((root / "status.json").read_text(encoding="utf-8"))


def snapshots(root: Path) -> list[str]:
    folder = updates_folder(root) / "snapshots"
    return sorted(path.name for path in folder.iterdir()) if folder.exists() else []


def assert_running(instance: FakeInstance, version: str) -> None:
    """Jess runs this release whole, with the data it had, and isn't paused."""
    assert (instance.running, instance.configured, instance.link) == (version, version, version)
    assert instance.database["data"] == DATA
    assert instance.vault == version
    assert instance.database["pause"] == "none"


def paused_throughout(instance: FakeInstance) -> bool:
    """From the snapshot to the pause's lift, no job may start and no write be accepted (D40)."""
    names = [name for name, _ in instance.trace]
    between = instance.trace[names.index("dump_database") : len(names) - names[::-1].index("resume") - 1]
    return all(pause == "read_only" for _, pause in between)


def test_a_newer_healthy_release_is_installed_with_its_files_and_the_data_kept(root: Path) -> None:
    instance = fake(root, Image("0.2.0"))

    assert run(instance) == 0

    assert_running(instance, "0.2.0")
    assert paused_throughout(instance)
    report = status(root)
    assert report["current"] == {"version": "0.2.0", "image": instance.registry["0.2.0"].image}
    assert report["last_update"]["outcome"] == "updated"  # type: ignore[index]
    assert run(instance) == 0
    assert "pull" not in [name for name, _ in instance.trace[-3:]]


def test_a_release_whose_layout_differs_gets_it_before_it_starts(root: Path) -> None:
    instance = fake(root, Image("0.2.0", layout=NEW_LAYOUT))

    assert run(instance) == 0

    assert_running(instance, "0.2.0")
    assert "For 0.2.0: Create vault" in instance.journal_lines


def test_each_slow_step_is_announced_before_it_starts(root: Path) -> None:
    instance = fake(root, Image("0.2.0"))

    assert run(instance) == 0

    announced = (
        "Running the security self-check",
        "Looking for a newer release",
        "Downloading Jess 0.2.0",
        "Preparing 0.2.0",
        "Pausing Jess",
        "Taking a snapshot",
        "Starting Jess 0.2.0",
    )
    said = [start for line in instance.journal_lines for start in announced if line.startswith(start)]
    assert said == list(announced)


@pytest.mark.parametrize(
    "broken",
    [
        Image("0.2.0", starts=False),
        Image("0.2.0", ready=False),
        # Its migration leaves a database the previous image can't start on: only the snapshot brings it back
        Image("0.2.0", ready=False, breaks_previous=True),
        Image("0.2.0", doctor_failures=("environment-secrets:jess-api-1",)),
        Image("0.2.0", ready=False, layout=NEW_LAYOUT),
    ],
    ids=["does-not-start", "not-ready", "breaks-the-previous-image", "new-self-check-failure", "new-layout"],
)
def test_an_unhealthy_release_is_rolled_back_with_the_snapshot_and_never_tried_again(root: Path, broken: Image) -> None:
    instance = fake(root, broken)

    assert run(instance) == 1

    assert_running(instance, "0.1.0")
    assert paused_throughout(instance)
    assert status(root)["last_update"]["outcome"] == "rolled_back"  # type: ignore[index]
    assert status(root)["failed_releases"] == ["0.2.0"]
    calls = len(instance.trace)
    assert run(instance) == 0
    assert "pull" not in [name for name, _ in instance.trace[calls:]]
    instance.registry["0.3.0"] = Image("0.3.0")
    assert run(instance) == 0
    assert_running(instance, "0.3.0")


@pytest.mark.parametrize(
    ("before", "after", "code", "version"),
    [
        ({"listeners"}, ("listeners",), 0, "0.2.0"),
        ({"listeners"}, ("listeners", "shared-folders:data"), 1, "0.1.0"),
        (set(), ("mail-sending",), 0, "0.2.0"),
    ],
    ids=["failing-before", "new-failure", "not-of-a-release"],
)
def test_only_a_self_check_failure_new_with_the_release_rolls_it_back(
    root: Path, before: set[str], after: tuple[str, ...], code: int, version: str
) -> None:
    instance = fake(root, Image("0.2.0", doctor_failures=after), failing_checks=before)

    assert run(instance) == code

    assert_running(instance, version)


def test_each_run_tells_jess_what_the_self_check_found_and_goes_on_when_jess_cant_take_it(root: Path) -> None:
    instance = fake(root, failing_checks={"listeners", NOT_MADE})
    assert run(instance) == 0
    instance.failing_checks = set()
    assert run(instance) == 0
    wrong = {"id": "listeners", "message": "listeners is wrong.", "made": True}
    unmade = {"id": NOT_MADE, "message": f"{NOT_MADE} is wrong.", "made": False}
    assert instance.self_checks == [[wrong, unmade], []]

    instance.registry["0.2.0"] = Image("0.2.0")
    instance.fail["report_self_check"] = "the admin API answered with 503"
    assert run(instance) == 0
    assert_running(instance, "0.2.0")


@pytest.mark.parametrize(
    "options",
    [
        {"registry_image": Image("0.2.0", signed=False)},
        {"free": 1024**3},
        {"fail": {"pull": "manifest unknown"}},
        {"fail": {"stage": "uv sync failed"}},
    ],
    ids=["unsigned", "too-little-disk", "pull-fails", "host-tools-fail"],
)
def test_a_release_that_cant_be_checked_or_staged_is_refused_before_jess_is_paused(
    root: Path, options: dict[str, object]
) -> None:
    image = options.pop("registry_image", Image("0.2.0"))
    instance = fake(root, image, **options)  # type: ignore[arg-type]

    assert run(instance) == 1

    assert "drain" not in [name for name, _ in instance.trace]
    assert_running(instance, "0.1.0")
    assert "0.2.0" not in status(root)["failed_releases"]  # type: ignore[operator]


@pytest.mark.parametrize(
    "options",
    [
        {"corrupt_dump": True},
        {"fail": {"dump_database": "pg_dump: error"}},
        {"fail": {"copy_config": "No space"}},
        {"fail": {"copy_vault": "database is locked"}},
    ],
    ids=["unreadable-dump", "dump-fails", "config-copy-fails", "vault-copy-fails"],
)
def test_a_failed_snapshot_stops_the_update_and_jess_resumes(root: Path, options: dict[str, object]) -> None:
    instance = fake(root, Image("0.2.0"), **options)  # type: ignore[arg-type]

    assert run(instance) == 1

    assert_running(instance, "0.1.0")
    assert snapshots(root) == []
    assert status(root)["last_update"]["outcome"] == "stopped"  # type: ignore[index]


def test_jobs_still_running_after_the_drain_timeout_are_interrupted(root: Path) -> None:
    instance = fake(root, Image("0.2.0"), jobs_until=float("inf"))
    started = instance.clock

    assert run(instance) == 0

    interrupted_at = [name for name, _ in instance.trace].index("interrupt")
    assert instance.trace[interrupted_at][1] == "draining"
    assert instance.clock - started >= DRAIN_TIMEOUT_SECONDS
    assert_running(instance, "0.2.0")


def calls_of(make: callable) -> int:  # type: ignore[valid-type]
    instance = make()
    run(instance)
    return instance.calls


@pytest.mark.parametrize(
    "target",
    [
        Image("0.2.0"),
        Image("0.2.0", ready=False, breaks_previous=True),
        Image("0.2.0", layout=NEW_LAYOUT),
        Image("0.2.0", layout=NEW_LAYOUT, ready=False),
    ],
    ids=["healthy", "breaks-the-previous-image", "new-layout", "new-layout-unhealthy"],
)
def test_an_update_killed_at_any_step_recovers_at_the_next_start(tmp_path: Path, target: Image) -> None:
    steps = calls_of(lambda: fake(tmp_path / "count", target))
    for kill_at in range(1, steps + 1):
        root = tmp_path / f"killed at {kill_at}"
        instance = fake(root, target, kill_at=kill_at)
        with pytest.raises(KilledError):
            run(instance)
        instance.kill_at = None
        if Store(updates_folder(root), root / "status.json").load().phase is not Phase.IDLE:
            instance.booting = 3  # rebooted: Docker is still starting the stack when the updater recovers

        run(instance)

        assert instance.running in {"0.1.0", "0.2.0"}, kill_at
        assert_running(instance, instance.running or "")
        assert status(root)["phase"] == Phase.IDLE


def test_a_failed_rollback_leaves_jess_stopped_and_the_snapshot_kept_until_recovered(root: Path) -> None:
    instance = fake(root, Image("0.2.0", ready=False), fail={"restore_database": "pg_restore: error"})

    assert run(instance) == 1

    assert instance.running is None
    report = status(root)
    assert report["phase"] == Phase.ROLLBACK_FAILED
    [snapshot] = snapshots(root)
    assert any(snapshot in step for step in report["recovery"])  # type: ignore[union-attr]
    text, code = render(instance, Store(updates_folder(root), root / "status.json").load())
    assert code == 1
    assert "sudo jess update --rollback" in text
    calls = len(instance.trace)
    assert run(instance) == 1
    assert instance.trace[calls:] == []
    assert instance.running is None

    instance.fail = {}
    assert run(instance, retry_rollback=True) == 1

    assert_running(instance, "0.1.0")
    assert status(root)["recovery"] == []


def test_after_several_updates_only_the_current_and_previous_releases_and_3_snapshots_remain(root: Path) -> None:
    instance = fake(root, Image("0.2.0"))
    for image in (Image("0.2.0"), Image("0.3.0", ready=False), Image("0.4.0"), Image("0.5.0")):
        instance.registry[image.version] = image
        run(instance)

    assert_running(instance, "0.5.0")
    assert instance.pulled == {"0.4.0", "0.5.0"}
    assert instance.tools == {"0.4.0", "0.5.0"}
    assert len(snapshots(root)) == 3
    assert snapshots(root)[-1].endswith("0.4.0-to-0.5.0")


def test_repaired_folders_are_recorded(root: Path) -> None:
    instance = fake(root, repairs=["Fix the owner and mode of /srv/jess/data"])

    assert run(instance) == 0

    events = status(root)["events"]
    assert [event["kind"] for event in events] == ["repair"]  # type: ignore[union-attr, index]
    assert "/srv/jess/data" in events[0]["message"]  # type: ignore[index]
