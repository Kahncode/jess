"""`jess install`: the order of the steps. Each step's decisions are in its own module."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from jess_host.install import jess, review, server, tailnet
from jess_host.install.access import offer_group, offer_ssh
from jess_host.install.actions import Action, apply, apply_all, describe
from jess_host.install.machine import InstallError, Machine
from jess_host.install.platforms import Platform, detect
from jess_host.install.prompts import Asker
from jess_host.install.release import Verify, check_version


@dataclass(frozen=True)
class Options:
    root: Path
    version: str
    repository: str
    dry_run: bool = False
    decline_fixes: bool = False  # answer no to every fix the review offers
    auth_key_file: Path | None = None


@dataclass
class Session:
    """One run of the installer: where it reads and writes, and whom it asks."""

    options: Options
    machine: Machine
    asker: Asker
    verify: Verify
    out: TextIO
    changes: list[str] = field(default_factory=list)

    def say(self, line: str = "") -> None:
        self.out.write(line + "\n")
        self.out.flush()

    def apply(self, actions: Sequence[Action]) -> None:
        apply_all(actions, self.machine, self.say)
        self.changes.extend(action.summary for action in actions)


def install(session: Session) -> int:
    """Exit code: 0 when Jess runs and its self-check passes, 1 when the installer stopped or the check failed."""
    try:
        # The version names the host tools' folder and the image: refuse anything but a release before it reaches either
        check_version(session.options.version)
        platform, facts = _reviewed(session)
        if session.options.dry_run:
            return jess.dry_run(session, facts)
        facts = _ready(session, platform, facts)
        jess.install_jess(session, jess.address(facts))
        offer_access(session, platform)
        return jess.finish(session, facts)
    except InstallError as error:
        session.say(f"\nStopped: {error}")
        return 1


def offer_access(session: Session, platform: Platform) -> None:
    offer_group(session)
    offer_ssh(session, server.gather(session.machine, platform, session.options.root))


def prepare(session: Session) -> tuple[Platform, server.Facts]:
    """The server reviewed, fixed as you say, and signed in to Tailscale: all there is to do before Jess itself."""
    check_version(session.options.version)
    platform, facts = _reviewed(session)
    return platform, _ready(session, platform, facts)


def _reviewed(session: Session) -> tuple[Platform, server.Facts]:
    platform = _platform(session.machine)
    session.say(f"Jess {session.options.version} on {platform}.\n")
    return platform, _review(session, platform)


def _ready(session: Session, platform: Platform, facts: server.Facts) -> server.Facts:
    facts = _sign_in(session, platform, _fix(session, platform, facts))
    _require(facts)
    return facts


def _platform(machine: Machine) -> Platform:
    """Refuse an unsupported system, or a user who isn't root, before anything else."""
    platform = detect(machine.kernel(), machine.read_text(Path("/etc/os-release")), machine.architecture())
    if machine.effective_uid() != 0:
        msg = "The installer changes the system: run it as root, with sudo."
        raise InstallError(msg)
    return platform


def _review(session: Session, platform: Platform) -> server.Facts:
    facts = server.gather(session.machine, platform, session.options.root)
    session.say("Review of this server:")
    for finding in review.review(facts, _fstab(session)):
        session.say(f"  {finding.status.value:<8} {finding.id}: {finding.message}")
    session.say()
    return facts


def _fix(session: Session, platform: Platform, facts: server.Facts) -> server.Facts:
    """Offer each fix, one at a time. A declined fix changes nothing."""
    fixed = False
    for finding in review.review(facts, _fstab(session)):
        if not finding.fixable:
            continue
        session.say(f"{finding.message} The fix:")
        for line in describe(finding.actions):
            session.say(line)
        if session.options.decline_fixes:
            session.say("Declined (--decline-fixes).\n")
            continue
        if session.asker.confirm(finding.question):
            session.apply(finding.actions)
            fixed = True
        session.say()
    return server.gather(session.machine, platform, session.options.root) if fixed else facts


def _sign_in(session: Session, platform: Platform, facts: server.Facts) -> server.Facts:
    tailscale = facts.tailscale
    if not tailscale.installed or tailscale.signed_in or tailscale.state != "NeedsLogin":
        return facts
    key_file = session.options.auth_key_file
    if key_file is not None:
        session.apply([tailnet.sign_in_with_key(key_file)])
    elif session.asker.choose("Sign in to Tailscale:", ["with a login link", "with an auth key"]) == 0:
        session.apply([tailnet.sign_in_with_link()])
    else:
        _sign_in_with_typed_key(session)
    return server.gather(session.machine, platform, session.options.root)


def _sign_in_with_typed_key(session: Session) -> None:
    key = session.asker.secret("Auth key (not shown): ")
    if not key:
        msg = "No auth key given: Tailscale isn't signed in"
        raise InstallError(msg)
    with session.machine.private_folder() as folder:
        # The key goes to `tailscale up` through a file only root can read, deleted right after
        path = folder / "auth-key"
        session.machine.write_file(path, key.encode(), user=0, group=0, mode=0o600)
        apply(tailnet.sign_in_with_key(path), session.machine)
        session.changes.append("Signed in to Tailscale")


def _require(facts: server.Facts) -> None:
    missing = [
        reason
        for needed, reason in (
            (facts.docker is server.Tool.WORKS, "Docker that works"),
            (facts.tailscale.signed_in, "Tailscale, signed in (`sudo tailscale up` if it is stopped)"),
            ((facts.cosign_major or 0) >= 3, "cosign 3 or later, to check the image's signature"),  # noqa: PLR2004
        )
        if not needed
    ]
    if missing:
        msg = f"Jess needs {'; '.join(missing)}. Run the installer again once they are there."
        raise InstallError(msg)


def _fstab(session: Session) -> str:
    return session.machine.read_text(Path("/etc/fstab")) or ""
