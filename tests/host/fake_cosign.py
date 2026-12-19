# ruff: noqa: T201 - a stand-in for a command, it prints its answers
"""
A stand-in for `cosign verify`, for the tests: it holds signatures in a JSON file and matches them as cosign does.

    python fake_cosign.py <state.json> verify <image>@<digest> [--certificate-… <value>]… --output json
    python fake_cosign.py <state.json> version

The state is `{"mode": "normal" | "offline" | "hang" | "garbage" | "other-digest", "signatures": {digest: [claims]}}`,
and optionally `"image"`, the repository its signatures are in (default ghcr.io/kahncode/jess). The claims are
those of each signature's certificate: `issuer`, `subject`, `repository`, `ref`, `trigger`. Like cosign, it needs
an identity and an issuer, compares each exact flag for equality and each `-regexp` flag as an unanchored search, and
answers exit 0 with the matching signatures as JSON, or a non-zero exit with the reason on stderr.
"""

import json
import re
import sys
import time
from pathlib import Path

IMAGE = "ghcr.io/kahncode/jess"
CLAIMS = {
    "--certificate-oidc-issuer": "issuer",
    "--certificate-identity": "subject",
    "--certificate-github-workflow-repository": "repository",
    "--certificate-github-workflow-ref": "ref",
    "--certificate-github-workflow-trigger": "trigger",
}


def matches(flags: dict[str, str], claims: dict[str, str]) -> bool:
    for flag, value in flags.items():
        if flag.endswith("-regexp"):
            if not re.search(value, claims[CLAIMS[flag.removesuffix("-regexp")]]):
                return False
        elif flag in CLAIMS and claims[CLAIMS[flag]] != value:
            return False
    return True


def main(state_path: str, command: str, *arguments: str) -> int:
    if command == "version":
        print("GitVersion:    v3.1.7")
        return 0
    return verify(state_path, command, *arguments)


def verify(state_path: str, command: str, reference: str, *rest: str) -> int:
    state = json.loads(Path(state_path).read_text(encoding="utf-8"))
    mode = state.get("mode", "normal")
    if mode == "hang":
        time.sleep(60)
    if mode == "offline":
        print("Error: getting signatures: Get https://ghcr.io/v2/: dial tcp: no such host", file=sys.stderr)
        return 1
    flags = dict(zip(rest[::2], rest[1::2], strict=True))
    has = {flag.removesuffix("-regexp") for flag in flags}
    if command != "verify" or not {"--certificate-identity", "--certificate-oidc-issuer"} <= has:
        print("Error: --certificate-identity and --certificate-oidc-issuer are required", file=sys.stderr)
        return 1
    image, _, digest = reference.partition("@")
    if mode == "garbage":
        print("Verification for the image -- ok")
        return 0
    if mode == "other-digest":
        digest = "sha256:" + "f" * 64
    signatures = state["signatures"].get(digest, []) if image == state.get("image", IMAGE) else []
    if not signatures:
        print("Error: no signatures found", file=sys.stderr)
        return 10
    if not any(matches(flags, claims) for claims in signatures):
        print("Error: no matching signatures: none of the expected identities matched", file=sys.stderr)
        return 12
    print(json.dumps([{"critical": {"image": {"docker-manifest-digest": digest}}, "optional": {}}]))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
