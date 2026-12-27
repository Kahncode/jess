"""The brain's and the sandbox's images: named by digest in the release's Compose file, verified, pulled, deleted when unused."""

from pathlib import Path

import pytest
from fake_releases import Image
from install_fakes import IMAGE_FILES, FakeMachine
from jess_host.image_signature import UntrustedImageError
from jess_host.install import part_images
from jess_host.install.machine import InstallError
from jess_host.update.images import unused_parts
from jess_host.update.ports import LocalImage, Release
from test_install import run
from test_update import fake
from test_update import run as update

BRAIN, SANDBOX = "ghcr.io/kahncode/jess-brain", "ghcr.io/kahncode/jess-sandbox"
FIRST, SECOND, THIRD = (f"{BRAIN}@sha256:{digit * 64}" for digit in "123")
SANDBOXED = f"{SANDBOX}@sha256:{'4' * 64}"
SHIPPED = Path(__file__).parents[2] / "deploy" / "compose.yaml"


def compose(brain: str, sandbox: str = SANDBOXED) -> str:
    named = SHIPPED.read_text(encoding="utf-8").replace("jess-brain:local", brain)
    return named.replace("jess-sandbox:local", sandbox)


def test_the_shipped_compose_file_runs_the_local_image_until_a_release_names_its_own() -> None:
    assert part_images.named_in(SHIPPED.read_text(encoding="utf-8")) == []
    assert part_images.named_in(compose(FIRST)) == [FIRST, SANDBOXED]
    assert part_images.named_in("name: jess\n") == []  # a release without either


@pytest.mark.parametrize("image", [f"{BRAIN}:latest", f"{BRAIN}@sha256:12", "other:local"])
def test_an_image_without_its_digest_is_refused(image: str) -> None:
    machine = FakeMachine()
    with pytest.raises(InstallError):
        part_images.fetch(machine, compose(image), lambda _repository, _digest: None)
    assert machine.commands == []


def test_the_installer_verifies_each_image_then_pulls_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(IMAGE_FILES, "deploy/compose.yaml", compose(FIRST).encode())
    machine = FakeMachine()
    code, output = run(machine)
    assert code == 0, output
    for image in (FIRST, SANDBOXED):
        assert f"{image} is signed" in output
        assert ("docker", "image", "inspect", "--format", "{{.Id}}", image) in machine.commands


def test_nothing_is_pulled_when_one_image_isn_t_signed() -> None:
    def refuse(repository: str, _digest: str) -> None:
        if repository == SANDBOX:
            msg = "no matching signatures"
            raise UntrustedImageError(msg)

    machine = FakeMachine()
    with pytest.raises(InstallError, match="failed verification"):
        part_images.fetch(machine, compose(FIRST), refuse)
    assert machine.commands == []


def test_signed_images_that_aren_t_here_are_pulled_by_their_digest() -> None:
    seen: list[tuple[str, str]] = []
    machine = FakeMachine()
    assert part_images.fetch(machine, compose(FIRST), lambda *image: seen.append(image)) == [FIRST, SANDBOXED]
    assert seen == [(BRAIN, FIRST.partition("@")[2]), (SANDBOX, SANDBOXED.partition("@")[2])]
    assert {("docker", "pull", FIRST), ("docker", "pull", SANDBOXED)} <= set(machine.commands)


def test_only_the_images_no_kept_release_names_are_unused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(IMAGE_FILES, "deploy/compose.yaml", compose(SECOND).encode())
    here = {BRAIN: (FIRST, SECOND), SANDBOX: (SANDBOXED,)}

    def images(repository: str) -> list[LocalImage]:
        return [LocalImage(image.partition("@")[2], (image,)) for image in here[repository]]

    assert unused_parts(FakeMachine(), [Release("0.2.0", "ghcr.io/kahncode/jess@x")], images) == [FIRST]


def test_after_updates_only_the_current_and_the_previous_images_stay(tmp_path: Path) -> None:
    instance = fake(tmp_path, Image("0.2.0", parts=frozenset({FIRST, SANDBOXED})), current="0.1.0")
    update(instance)
    for version, image in (("0.3.0", SECOND), ("0.4.0", THIRD)):
        instance.registry[version] = Image(version, parts=frozenset({image, SANDBOXED}))
        update(instance)
    assert instance.configured == "0.4.0"
    assert instance.parts == {SECOND, THIRD, SANDBOXED}
