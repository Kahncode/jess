"""
Accept only images signed by this repository's release workflow (D41, tech §1.10).

The installer and the updater call `verify_image` with the digest they are about to run, before running it. The image
is signed keylessly by the release workflow (`.github/workflows/release.yaml`, cosign with the workflow's own GitHub
identity), so the check is against that identity, never a key: the certificate must have been issued by GitHub
Actions to this repository's release workflow, run by hand on `main`. cosign checks the signature, the certificate and
the transparency log; this module gives it the identity to require and reads its answer.

It fails closed: an unsigned image, another signer, and any failure to check (cosign missing or too old, no network,
a timeout, an answer it can't read) all raise `UntrustedImageError`.
"""

import json
import re
import subprocess
from collections.abc import Sequence

IMAGE = "ghcr.io/kahncode/jess"
REPOSITORY = "Kahncode/jess"
WORKFLOW_PATH = ".github/workflows/release.yaml"
WORKFLOW_REF = "refs/heads/main"
TRIGGER = "workflow_dispatch"
# The certificate's subject: the workflow file, at the ref it ran on
SIGNER = f"https://github.com/{REPOSITORY}/{WORKFLOW_PATH}@{WORKFLOW_REF}"
ISSUER = "https://token.actions.githubusercontent.com"

DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
# A repository on a registry: another one than IMAGE serves a copy, whose signature must still be the workflow's
REPOSITORY_NAME = re.compile(r"^[a-z0-9][a-z0-9.-]*(:\d+)?(/[a-z0-9]+([._-][a-z0-9]+)*)+$")
TIMEOUT_SECONDS = 300


class UntrustedImageError(Exception):
    """The image isn't proven to come from the release workflow: don't run it."""


def cosign_arguments(digest: str, image: str = IMAGE) -> list[str]:
    """`cosign verify` of the image by digest, requiring every claim of the release workflow's certificate."""
    return [
        "verify",
        f"{image}@{digest}",
        "--certificate-oidc-issuer",
        ISSUER,
        "--certificate-identity",
        SIGNER,
        "--certificate-github-workflow-repository",
        REPOSITORY,
        "--certificate-github-workflow-ref",
        WORKFLOW_REF,
        "--certificate-github-workflow-trigger",
        TRIGGER,
        "--output",
        "json",
    ]


def verify_image(
    digest: str, *, image: str = IMAGE, cosign: Sequence[str] = ("cosign",), timeout: float = TIMEOUT_SECONDS
) -> None:
    """
    Return only when the image `digest` (`sha256:…`) is signed by the release workflow; raise otherwise.

    `image` is the repository to read it from: IMAGE, or a mirror of it, whose signatures must be the same.
    """
    if not DIGEST.fullmatch(digest):
        msg = f"Not an image digest: {digest!r}"
        raise UntrustedImageError(msg)
    if not REPOSITORY_NAME.fullmatch(image):
        msg = f"Not an image repository: {image!r}"
        raise UntrustedImageError(msg)
    try:
        result = subprocess.run(  # noqa: S603 - fixed arguments, the digest is checked above
            [*cosign, *cosign_arguments(digest, image)], capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError as error:
        msg = "Can't check the image's signature: cosign isn't installed"
        raise UntrustedImageError(msg) from error
    except subprocess.TimeoutExpired as error:
        msg = f"Can't check the image's signature: cosign didn't answer within {timeout:g} seconds"
        raise UntrustedImageError(msg) from error
    except OSError as error:
        msg = f"Can't check the image's signature: {error}"
        raise UntrustedImageError(msg) from error
    if result.returncode != 0:
        reason = result.stderr.strip().splitlines()[-1:] or ["no reason given"]
        msg = f"The image isn't signed by {REPOSITORY}'s release workflow, or it can't be checked: {reason[0]}"
        raise UntrustedImageError(msg)
    _check_answer(result.stdout, digest)


def _check_answer(stdout: str, digest: str) -> None:
    """After cosign said yes, its answer must be a list of the signatures it verified, each for this very digest."""
    try:
        signatures = json.loads(stdout)
        digests = {signature["critical"]["image"]["docker-manifest-digest"] for signature in signatures}
    except (ValueError, TypeError, KeyError) as error:
        msg = "Can't check the image's signature: cosign's answer can't be read"
        raise UntrustedImageError(msg) from error
    if digests != {digest}:
        msg = f"cosign verified signatures of {sorted(digests)}, not of {digest}"
        raise UntrustedImageError(msg)
