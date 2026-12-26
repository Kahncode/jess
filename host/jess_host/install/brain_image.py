"""
The image of the `brain` container, which a release's Compose file names by digest (tech §1.10).

The Compose file comes out of Jess's verified image, so the digest is the release's own. The brain's image is signed by
the same workflow and is checked the same way before it is pulled. Built from the sources, it is named by a local tag.
"""

import re

from jess_host.image_signature import DIGEST
from jess_host.install import release
from jess_host.install.machine import InstallError, Machine

VARIABLE = "JESS_BRAIN_IMAGE"
LOCAL = "jess-brain:local"
_NAMED = re.compile(rf"^\s*image: \$\{{{VARIABLE}:-(?P<image>[^}}\s]+)\}}\s*$", re.MULTILINE)


def named_in(compose: str) -> str | None:
    """`repository@sha256:…`; None when there is nothing to fetch: a release without a brain, or a local image."""
    named = _NAMED.search(compose)
    if named is None:
        if VARIABLE not in compose:
            return None
        msg = "The release's Compose file doesn't say which image the brain container runs"
        raise InstallError(msg)
    image = named["image"]
    if image == LOCAL:
        return None
    if not DIGEST.fullmatch(image.partition("@")[2]):
        msg = f"The release's Compose file names the brain's image without its digest: {image}"
        raise InstallError(msg)
    return image


def fetch(machine: Machine, compose: str, verify: release.Verify) -> str | None:
    """The brain's image, verified, then pulled unless it is here. Before anything of the release starts."""
    image = named_in(compose)
    if image is None:
        return None
    repository, _, digest = image.partition("@")
    release.verified(repository, digest, verify)
    if machine.run(["docker", "image", "inspect", "--format", "{{.Id}}", image]).code != 0:
        pulled = machine.run(["docker", "pull", image])
        if pulled.code != 0:
            msg = f"Can't pull {image}: {(pulled.stderr.strip().splitlines() or ['no answer'])[-1]}"
            raise InstallError(msg)
    return image
