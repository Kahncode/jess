# ruff: noqa: T201, S603, S607 - a CI tool: it runs docker and prints the digest
"""
For CI's `update` job: build a release of this checkout, publish it to a local registry, and sign it with fake cosign.

    python tests/host/publish_release.py <version> <repository> <cosign state.json> [--unsigned] [--broken] [--adds NAME]

The release's Compose file ends with a line naming its version, so the job can tell which release's file is installed.
`--broken` adds a migration that leaves the database unusable to this release and to the previous one: only a
restored snapshot brings the previous release back. `--adds` gives the release's layout a folder, `NAME/`, and a secret,
`config/secrets/NAME`, which its API mounts: the stack can't start without them. `--unsigned` publishes it without a signature. The local tag is
removed once pushed, so the updater pulls the release from the registry, as from GHCR.
"""

import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "deploy" / "compose.yaml"
LAYOUT = ROOT / "host" / "jess_host" / "install" / "layout.py"
BREAKING_MIGRATION = ROOT / "jess" / "migrations" / "versions" / "9999_ci_broken.py"
RELEASE_WORKFLOW = {
    "issuer": "https://token.actions.githubusercontent.com",
    "subject": "https://github.com/Kahncode/jess/.github/workflows/release.yaml@refs/heads/main",
    "repository": "Kahncode/jess",
    "ref": "refs/heads/main",
    "trigger": "workflow_dispatch",
}


def head_revision() -> str:
    versions = sorted(path.name for path in BREAKING_MIGRATION.parent.glob("[0-9][0-9][0-9][0-9]_*.py"))
    return versions[-1][:4]


def breaking_migration() -> str:
    # The worker's tick needs worker_ticks: without it, no release is ready
    return f'''"""CI only: a migration that leaves the database unusable to this release and the previous one."""

from alembic import op

revision = "9999"
down_revision = "{head_revision()}"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.rename_table("worker_ticks", "worker_ticks_broken")


def downgrade() -> None:
    op.rename_table("worker_ticks_broken", "worker_ticks")
'''


def with_addition(compose: str, layout: str, name: str) -> tuple[str, str]:
    """The Compose file and the host tools' layout, with one more folder and one more secret for the API."""
    mount = (
        f"      - type: bind\n        source: ${{JESS_ROOT:-/srv/jess}}/{name}\n        target: /srv/jess/{name}\n"
        "        bind: {create_host_path: false}\n"
    )
    file = f"  {name}:\n    file: ${{JESS_ROOT:-/srv/jess}}/config/secrets/{name}\n"
    for anchor, replacement in (
        ("    volumes:\n      - &data\n", f"    volumes:\n{mount}      - &data\n"),
        (
            "[db_app_password, updater_token, secrets_token, brain_token, sandbox_token]",
            f"[db_app_password, updater_token, secrets_token, brain_token, sandbox_token, {name}]",
        ),
        ("\nsecrets:\n", f"\nsecrets:\n{file}"),
    ):
        if compose.count(anchor) != 1:
            msg = f"deploy/compose.yaml has changed: {anchor!r} isn't in it once"
            raise ValueError(msg)
        compose = compose.replace(anchor, replacement)
    layout += (
        f'\nFOLDERS = (*FOLDERS, Spec("{name}", USER, GROUP, 0o700))\n'
        f'SECRETS = (*SECRETS, Spec("config/secrets/{name}", USER, GROUP, 0o400))\n'
    )
    return compose, layout


def build(version: str, reference: str, *, broken: bool, adds: str | None) -> None:
    original, original_layout = COMPOSE.read_text(encoding="utf-8"), LAYOUT.read_text(encoding="utf-8")
    compose, layout = with_addition(original, original_layout, adds) if adds else (original, original_layout)
    try:
        COMPOSE.write_text(f"{compose}# The CI release {version}\n", encoding="utf-8")
        LAYOUT.write_text(layout, encoding="utf-8")
        if broken:
            BREAKING_MIGRATION.write_text(breaking_migration(), encoding="utf-8")
        subprocess.run(
            ["docker", "buildx", "build", "--load", "--file", "jess/Dockerfile", "--tag", reference,
             "--build-arg", f"VERSION={version}", "--build-arg", "COMMIT=ci", "."],
            cwd=ROOT,
            check=True,
        )  # fmt: skip
    finally:
        COMPOSE.write_text(original, encoding="utf-8")
        LAYOUT.write_text(original_layout, encoding="utf-8")
        BREAKING_MIGRATION.unlink(missing_ok=True)


def publish(reference: str, repository: str) -> str:
    subprocess.run(["docker", "push", reference], check=True)
    inspected = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", reference],
        check=True,
        capture_output=True,
        text=True,
    )
    digest = next(ref for ref in json.loads(inspected.stdout) if ref.startswith(f"{repository}@")).partition("@")[2]
    subprocess.run(["docker", "image", "rm", reference], check=True)
    return digest


def sign(state_path: Path, repository: str, digest: str) -> None:
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    state["image"] = repository
    state.setdefault("signatures", {})[digest] = [RELEASE_WORKFLOW]
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build, publish and sign a release, for CI's update job.")
    parser.add_argument("version")
    parser.add_argument("repository")
    parser.add_argument("cosign_state", type=Path)
    parser.add_argument("--unsigned", action="store_true")
    parser.add_argument("--broken", action="store_true")
    parser.add_argument("--adds", metavar="NAME", help="a folder and a secret this release needs")
    args = parser.parse_args()
    reference = f"{args.repository}:{args.version}"
    build(args.version, reference, broken=args.broken, adds=args.adds)
    digest = publish(reference, args.repository)
    if not args.unsigned:
        sign(args.cosign_state, args.repository, digest)
    print(digest)


if __name__ == "__main__":
    main()
