"""Only images signed by this repository's release workflow are accepted, and any doubt refuses (D41)."""

import json
import sys
from pathlib import Path

import pytest
from jess_host.image_signature import UntrustedImageError, verify_image

FAKE_COSIGN = Path(__file__).with_name("fake_cosign.py")
DIGEST = "sha256:" + "a" * 64
RELEASE = {
    "issuer": "https://token.actions.githubusercontent.com",
    "subject": "https://github.com/Kahncode/jess/.github/workflows/release.yaml@refs/heads/main",
    "repository": "Kahncode/jess",
    "ref": "refs/heads/main",
    "trigger": "workflow_dispatch",
}


def cosign(tmp_path: Path, signatures: list[dict[str, str]], mode: str = "normal") -> tuple[str, ...]:
    """The fake cosign, holding these signatures of DIGEST, in a folder whose name needs quoting."""
    folder = tmp_path / "état cosign"
    folder.mkdir()
    state = folder / "state.json"
    state.write_text(json.dumps({"mode": mode, "signatures": {DIGEST: signatures}}), encoding="utf-8")
    return (sys.executable, str(FAKE_COSIGN), str(state))


def test_accepts_an_image_signed_by_the_release_workflow(tmp_path: Path) -> None:
    verify_image(DIGEST, cosign=cosign(tmp_path, [RELEASE]))


FORK = "https://github.com/someone/jess/.github/workflows/release.yaml@refs/heads/main"
OTHER_WORKFLOW = "https://github.com/Kahncode/jess/.github/workflows/ci.yaml@refs/heads/main"
BRANCH = "https://github.com/Kahncode/jess/.github/workflows/release.yaml@refs/heads/feat/x"


@pytest.mark.parametrize(
    ("signatures", "mode"),
    [
        pytest.param([], "normal", id="unsigned"),
        pytest.param([{**RELEASE, "subject": FORK, "repository": "someone/jess"}], "normal", id="another repository"),
        pytest.param([{**RELEASE, "subject": OTHER_WORKFLOW}], "normal", id="another workflow"),
        pytest.param([{**RELEASE, "subject": BRANCH, "ref": "refs/heads/feat/x"}], "normal", id="another branch"),
        pytest.param([{**RELEASE, "trigger": "push"}], "normal", id="another trigger"),
        pytest.param([{**RELEASE, "issuer": "https://accounts.google.com"}], "normal", id="another issuer"),
        pytest.param([RELEASE], "offline", id="registry unreachable"),
        pytest.param([RELEASE], "garbage", id="unreadable answer"),
        pytest.param([RELEASE], "other-digest", id="answer for another digest"),
    ],
)
def test_refuses(tmp_path: Path, signatures: list[dict[str, str]], mode: str) -> None:
    with pytest.raises(UntrustedImageError):
        verify_image(DIGEST, cosign=cosign(tmp_path, signatures, mode))


def test_refuses_when_cosign_hangs(tmp_path: Path) -> None:
    with pytest.raises(UntrustedImageError):
        verify_image(DIGEST, cosign=cosign(tmp_path, [RELEASE], "hang"), timeout=0.5)


def test_refuses_without_cosign(tmp_path: Path) -> None:
    with pytest.raises(UntrustedImageError):
        verify_image(DIGEST, cosign=(str(tmp_path / "no cosign here"),))


@pytest.mark.parametrize("digest", ["latest", "sha256:" + "A" * 64, f"{DIGEST} --certificate-identity-regexp=.*"])
def test_refuses_what_is_not_a_digest(tmp_path: Path, digest: str) -> None:
    with pytest.raises(UntrustedImageError):
        verify_image(digest, cosign=cosign(tmp_path, [RELEASE]))


@pytest.mark.parametrize("image", ["--certificate-identity-regexp=.*", "ghcr.io", "Ghcr.io/kahncode/jess", "a b/jess"])
def test_refuses_what_is_not_a_repository(tmp_path: Path, image: str) -> None:
    with pytest.raises(UntrustedImageError):
        verify_image(DIGEST, image=image, cosign=cosign(tmp_path, [RELEASE]))


def test_a_mirror_needs_the_release_workflow_signature_too(tmp_path: Path) -> None:
    mirror = "localhost:5000/jess"
    state = Path(cosign(tmp_path, [{**RELEASE, "subject": FORK}])[-1])
    state.write_text(json.dumps({"image": mirror, "signatures": {DIGEST: [{**RELEASE, "subject": FORK}]}}), "utf-8")
    with pytest.raises(UntrustedImageError):
        verify_image(DIGEST, image=mirror, cosign=(sys.executable, str(FAKE_COSIGN), str(state)))
    state.write_text(json.dumps({"image": mirror, "signatures": {DIGEST: [RELEASE]}}), "utf-8")
    verify_image(DIGEST, image=mirror, cosign=(sys.executable, str(FAKE_COSIGN), str(state)))
