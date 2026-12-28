"""
The images of `brain` and `sandbox`, which a release's Compose file names by digest (tech §1.10).

The Compose file comes out of Jess's verified image, so the digests are the release's own. These images are signed by
the same workflow and are checked the same way before they are pulled. Built from the sources, each has a local tag.
"""

import re

from jess_host.image_signature import DIGEST
from jess_host.install import release
from jess_host.install.machine import InstallError, Machine

# The variable that can name another image, and the tag of the one built from the sources
LOCAL = {"JESS_BRAIN_IMAGE": "jess-brain:local", "JESS_SANDBOX_IMAGE": "jess-sandbox:local"}


def named_in(compose: str) -> list[str]:
    """Each `repository@sha256:…`. Not a local image, nor a container the release doesn't have."""
    named = {variable: _named(compose, variable) for variable in LOCAL}
    return [image for variable, image in named.items() if image is not None and image != LOCAL[variable]]


def _named(compose: str, variable: str) -> str | None:
    if variable not in compose:
        return None
    named = re.search(rf"^\s*image: \$\{{{variable}:-(?P<image>[^}}\s]+)\}}\s*$", compose, re.MULTILINE)
    if named is None:
        msg = f"The release's Compose file doesn't say which image {variable} stands for"
        raise InstallError(msg)
    image = named["image"]
    if image != LOCAL[variable] and not DIGEST.fullmatch(image.partition("@")[2]):
        msg = f"The release's Compose file names an image without its digest: {image}"
        raise InstallError(msg)
    return image


def fetch(machine: Machine, compose: str, verify: release.Verify) -> list[str]:
    """The images, all verified, then pulled unless they are here. Before anything of the release starts."""
    images = named_in(compose)
    for image in images:
        repository, _, digest = image.partition("@")
        release.verified(repository, digest, verify)
    for image in images:
        if machine.run(["docker", "image", "inspect", "--format", "{{.Id}}", image]).code != 0:
            pulled = machine.run(["docker", "pull", image])
            if pulled.code != 0:
                msg = f"Can't pull {image}: {(pulled.stderr.strip().splitlines() or ['no answer'])[-1]}"
                raise InstallError(msg)
    return images
