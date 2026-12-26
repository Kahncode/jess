"""The brain's image: named by digest in the release's Compose file, verified, pulled, and deleted when unused."""

from pathlib import Path

import pytest
from fake_releases import Image
from install_fakes import IMAGE_FILES, FakeMachine
from jess_host.image_signature import UntrustedImageError
from jess_host.install import brain_image, layout, stack
from jess_host.install.machine import InstallError
from jess_host.update.images import unused_brains
from jess_host.update.ports import LocalImage, Release
from test_install import run
from test_update import fake
from test_update import run as update

BRAIN = "ghcr.io/kahncode/jess-brain"
FIRST, SECOND, THIRD = (f"{BRAIN}@sha256:{digit * 64}" for digit in "123")
SHIPPED = Path(__file__).parents[2] / "deploy" / "compose.yaml"


def compose(image: str) -> str:
    return SHIPPED.read_text(encoding="utf-8").replace(brain_image.LOCAL, image)


def test_the_shipped_compose_file_runs_the_local_image_until_a_release_names_its_own() -> None:
    assert brain_image.named_in(compose(brain_image.LOCAL)) is None
    assert brain_image.named_in(compose(FIRST)) == FIRST
    assert brain_image.named_in("name: jess\n") is None  # a release without a brain


@pytest.mark.parametrize("image", [f"{BRAIN}:latest", f"{BRAIN}@sha256:12", "other:local"])
def test_an_image_without_its_digest_is_refused(image: str) -> None:
    machine = FakeMachine()
    with pytest.raises(InstallError):
        brain_image.fetch(machine, compose(image), lambda _repository, _digest: None)
    assert machine.commands == []


def test_the_installer_verifies_the_brain_s_image_then_pulls_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(IMAGE_FILES, "deploy/compose.yaml", compose(FIRST).encode())
    machine = FakeMachine()
    code, output = run(machine)
    assert code == 0, output
    assert f"{FIRST} is signed" in output
    assert ("docker", "image", "inspect", "--format", "{{.Id}}", FIRST) in machine.commands


def test_an_unsigned_image_is_never_pulled() -> None:
    def refuse(_repository: str, _digest: str) -> None:
        msg = "no matching signatures"
        raise UntrustedImageError(msg)

    machine = FakeMachine()
    with pytest.raises(InstallError, match="failed verification"):
        brain_image.fetch(machine, compose(FIRST), refuse)
    assert machine.commands == []


def test_a_signed_image_that_isn_t_here_is_pulled_by_its_digest() -> None:
    seen: list[tuple[str, str]] = []
    machine = FakeMachine()
    assert brain_image.fetch(machine, compose(FIRST), lambda *image: seen.append(image)) == FIRST
    assert seen == [(BRAIN, FIRST.partition("@")[2])]
    assert ("docker", "pull", FIRST) in machine.commands


def test_only_the_images_no_kept_release_names_are_unused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(IMAGE_FILES, "deploy/compose.yaml", compose(SECOND).encode())
    here = [LocalImage(image.partition("@")[2], (image,)) for image in (FIRST, SECOND)]
    asked: list[str] = []

    def images(repository: str) -> list[LocalImage]:
        asked.append(repository)
        return here

    assert unused_brains(FakeMachine(), [Release("0.2.0", "ghcr.io/kahncode/jess@x")], images) == [FIRST]
    assert asked == [BRAIN]


def test_after_updates_only_the_current_and_the_previous_brains_stay(tmp_path: Path) -> None:
    instance = fake(tmp_path, Image("0.2.0", brain=FIRST), current="0.1.0")
    update(instance)
    for version, brain in (("0.3.0", SECOND), ("0.4.0", THIRD)):
        instance.registry[version] = Image(version, brain=brain)
        update(instance)
    assert instance.configured == "0.4.0"
    assert instance.brains == {SECOND, THIRD}


def test_the_index_is_a_folder_of_jess_and_the_brain_a_service() -> None:
    [index] = [spec for spec in layout.FOLDERS if spec.relative == layout.INDEX]
    assert (index.user, index.mode) == (layout.USER, 0o700)
    assert "brain" in stack.SERVICES
