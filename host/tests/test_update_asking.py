"""
Updates that ask first (tech §1.10), on the fake instance.

The timer follows the mode, a yes installs that exact image in the next window, and each result reaches Jess once.
"""

import json
from pathlib import Path

import pytest
from jess_host.update.asking import plain_notes
from jess_host.update.context import Context, updates_folder
from jess_host.update.flow import How, update
from jess_host.update.ports import Answer, Mode
from jess_host.update.state import Store
from update_fakes import FakeInstance, Image


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "srv jess é"


def fake(root: Path, *images: Image, mode: Mode = Mode.ASK, **options: object) -> FakeInstance:
    registry = {image.version: image for image in (Image("0.1.0"), *images)}
    return FakeInstance(root, registry, "0.1.0", mode=mode, **options)  # type: ignore[arg-type]


def run(instance: FakeInstance, how: How = How.SCHEDULED) -> int:
    store = Store(updates_folder(instance.root), instance.root / "status.json")
    return update(Context.open(instance, store), how=how)


def calls(instance: FakeInstance) -> list[str]:
    return [name for name, _ in instance.trace]


def outcomes(instance: FakeInstance) -> list[tuple[str | None, str | None]]:
    return sorted((result["version"], result["outcome"]) for result in instance.reported.values())


def test_automatic_by_the_timer_installs_as_before(root: Path) -> None:
    instance = fake(root, Image("0.2.0"), mode=Mode.AUTO)

    assert run(instance) == 0

    assert instance.running == "0.2.0"
    assert instance.offered == []


def test_in_ask_mode_a_yes_installs_that_version_in_the_next_window_only(root: Path) -> None:
    instance = fake(root, Image("0.2.0"))

    assert run(instance) == 0
    assert run(instance) == 0

    assert instance.running == "0.1.0"
    assert "drain" not in calls(instance)
    [offered] = instance.offered
    instance.answers[offered] = Answer.INSTALL
    assert run(instance, How.CHECK) == 0
    assert instance.running == "0.1.0"

    assert run(instance) == 0

    assert instance.running == "0.2.0"
    [result] = instance.reported.values()
    assert (result["outcome"], result["version"], result["from_version"]) == ("updated", "0.2.0", "0.1.0")
    assert result["notes"] == "Features\n\n- web: what 0.2.0 brings (abc1234)"


def test_a_yes_never_installs_another_image_of_the_same_version(root: Path) -> None:
    instance = fake(root, Image("0.2.0"))
    run(instance)
    instance.answers[instance.offered[0]] = Answer.INSTALL
    rebuilt = Image("0.2.0", build=1)
    instance.registry["0.2.0"] = rebuilt
    instance.pulled.discard("0.2.0")

    assert run(instance) == 0

    assert instance.running == "0.1.0"
    assert instance.offered[-1] == rebuilt.image


def test_an_image_that_fails_verification_is_never_offered(root: Path) -> None:
    instance = fake(root, Image("0.2.0", signed=False))

    assert run(instance) == 1

    assert instance.offered == []
    assert outcomes(instance) == [("0.2.0", "failed")]
    run(instance)
    assert len(instance.reported) == 1


def test_a_skipped_version_is_not_offered_again_and_the_next_one_is(root: Path) -> None:
    instance = fake(root, Image("0.2.0"))
    run(instance)
    instance.answers[instance.offered[0]] = Answer.SKIP

    assert run(instance) == 0
    offers = calls(instance).count("offer")
    assert run(instance) == 0

    assert calls(instance).count("offer") == offers
    assert instance.running == "0.1.0"
    instance.registry["0.3.0"] = Image("0.3.0")
    run(instance)
    assert instance.offered[-1] == instance.registry["0.3.0"].image
    # By hand, a skipped version installs all the same
    assert run(instance, How.BY_HAND) == 0
    assert instance.running == "0.3.0"


@pytest.mark.parametrize("unreadable", ["update_mode", "offer", "answer"])
def test_when_jess_cant_be_asked_the_timer_installs_nothing_and_by_hand_still_does(root: Path, unreadable: str) -> None:
    instance = fake(root, Image("0.2.0"), mode=Mode.AUTO, fail={unreadable: "the admin API doesn't answer"})
    if unreadable != "update_mode":
        instance.mode = Mode.ASK

    assert run(instance) == 1

    assert instance.running == "0.1.0"
    assert "drain" not in calls(instance)
    events = json.loads((root / "status.json").read_text(encoding="utf-8"))["events"]
    assert "the admin API doesn't answer" in events[-1]["message"]
    assert run(instance, How.BY_HAND) == 0
    assert instance.running == "0.2.0"


def test_each_result_reaches_jess_once_a_missed_one_at_the_next_run(root: Path) -> None:
    instance = fake(root, Image("0.2.0", ready=False), mode=Mode.AUTO, fail={"report": "the admin API doesn't answer"})

    assert run(instance) == 1
    assert instance.reported == {}

    instance.fail = {}
    instance.registry["0.3.0"] = Image("0.3.0")
    assert run(instance) == 0
    assert run(instance) == 0

    assert outcomes(instance) == [("0.2.0", "rolled_back"), ("0.3.0", "updated")]
    assert calls(instance).count("report") == 2 + 1  # the one refused, then each once


@pytest.mark.parametrize(
    ("markdown", "plain"),
    [
        (
            "## Features\n\n- **web:** faster `week` (abc1234)\n\n\n## Fixes\n* one\n",
            "Features\n\n- web: faster week (abc1234)\n\nFixes\n- one",
        ),
        ("", ""),
        ("x" * 30000, "x" * 20000),
    ],
    ids=["sections", "empty", "too-long"],
)
def test_release_notes_reach_jess_as_plain_text(markdown: str, plain: str) -> None:
    assert plain_notes(markdown) == plain
