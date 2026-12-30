"""Jess itself: its user and folders, the verified image, its files, the stack, and the app on the tailnet."""

import time
from pathlib import Path
from typing import TYPE_CHECKING

from jess_host.go_back import unit
from jess_host.home_route import unit as home_route_unit
from jess_host.install import host_tools, layout, part_images, release, release_note, stack, tailnet
from jess_host.install.actions import describe
from jess_host.install.machine import InstallError
from jess_host.install.review import review
from jess_host.install.server import Facts, Tool
from jess_host.install.ssh import Exposure, ssh_state
from jess_host.restore_test import unit as restore_test_unit
from jess_host.update import timer
from jess_host.update.state import timestamp

if TYPE_CHECKING:
    from jess_host.install.run import Session

DEFAULT_APP_PORT = "8080"


def install_jess(session: Session, address: str) -> None:
    options = session.options
    session.say(f"Installing Jess {options.version} in {options.root}.")
    place(session, address, f"Install Jess {options.version}?")
    if session.changes or not stack.running(session.machine, options.root):
        session.apply([stack.start(options.root)])
    open_to_tailnet(session)


def place(session: Session, address: str, question: str) -> None:
    """All that Jess needs to start: its user, folders and secrets, the verified image, its files and host tools."""
    options, machine, root = session.options, session.machine, session.options.root
    first = layout.changes(machine, root)
    for line in describe(first):
        session.say(line)
    if not session.asker.confirm(question):
        msg = "You chose not to install Jess"
        raise InstallError(msg)
    session.apply(first)
    digest = release.pull(machine, options.repository, options.version)
    image = release.verified(options.repository, digest, session.verify)
    session.say(f"  - {image} is signed by Jess's release workflow.")
    with release.image_files(machine, image) as files:
        compose = machine.read_text(files / "deploy" / "compose.yaml") or ""
        for part in part_images.fetch(machine, compose, session.verify):
            session.say(f"  - {part} is signed by Jess's release workflow.")
        session.apply(stack.files(machine, root, files / "deploy"))
        session.apply(layout.env_file(machine, root, _env(layout.ids(machine), root, image, address)))
        session.apply(release_note.actions(machine, root, options.version, timestamp(time.time())))
        session.apply(host_tools.install(machine, options.version, files))
    session.apply(host_tools.link(machine, options.version))


def open_to_tailnet(session: Session) -> None:
    """Once Jess runs: the app on the tailnet, and what systemd runs for it."""
    machine, root = session.machine, session.options.root
    _serve(session)
    session.apply(timer.actions(machine, root, layout.env_values(machine, root).get(timer.SETTING)))
    session.apply(unit.actions(machine, root))
    session.apply(home_route_unit.actions(machine, root))
    session.apply(restore_test_unit.actions(machine, root))


def address(facts: Facts) -> str:
    """Jess's address: the server's name on the tailnet, over HTTPS. Passkeys are bound to it (tech §1.9)."""
    if not facts.tailscale.dns_name:
        msg = "Tailscale gives this server no name: turn on MagicDNS for the tailnet, then run the installer again"
        raise InstallError(msg)
    return f"https://{facts.tailscale.dns_name}"


def _env(ids: layout.Ids, root: Path, image: str, address: str) -> dict[str, str]:
    uid, gid = ids.uid(layout.USER), ids.gid(layout.GROUP)
    if uid is None or gid is None:
        msg = f"The {layout.USER} user or group is missing"
        raise InstallError(msg)
    return {
        "JESS_ROOT": str(root),
        "JESS_UID": str(uid),
        "JESS_GID": str(gid),
        "JESS_IMAGE": image,
        "JESS_ADDRESS": address,
    }


def _serve(session: Session) -> None:
    serve = tailnet.read_serve(session.machine)
    if serve.funnel:
        msg = f"Tailscale Funnel is on for port {tailnet.HTTPS_PORT}, which would put Jess on the internet. Turn it off (`sudo tailscale funnel reset`), then run the installer again"
        raise InstallError(msg)
    if serve.taken_by:
        msg = f"Tailscale already serves {serve.taken_by} on port {tailnet.HTTPS_PORT}, which Jess needs. Move it, then run the installer again"
        raise InstallError(msg)
    if not serve.configured:
        session.apply([tailnet.serve(_app_port(session))])


def _app_port(session: Session) -> int:
    value = layout.env_values(session.machine, session.options.root).get("JESS_APP_PORT") or DEFAULT_APP_PORT
    if not value.isdigit():
        msg = f"JESS_APP_PORT in config/.env isn't a port: {value!r}"
        raise InstallError(msg)
    return int(value)


def finish(session: Session, facts: Facts) -> int:
    checked = self_check(session)
    if not session.changes:
        session.say(f"\nNothing changed: Jess {session.options.version} was already installed as it should be.")
    session.say(f"\nJess is at {address(facts)}, from your devices on the tailnet.")
    code = setup_code(session)
    return 0 if checked and code else 1


def self_check(session: Session) -> bool:
    session.say("\nThe security self-check:")
    checked = session.machine.run(
        [str(host_tools.COMMAND), "doctor", "--security", "--root", str(session.options.root)], interactive=True
    )
    if checked.code != 0:
        session.say("The self-check found a failure: fix it as it says, then run `sudo jess doctor --security`.")
    return checked.code == 0


def setup_code(session: Session) -> bool:
    # Printed by the command straight to the terminal: the installer never holds the code
    code = session.machine.run(
        [str(host_tools.COMMAND), "setup-code", "--root", str(session.options.root)], interactive=True
    )
    if code.code != 0:
        session.say("No setup code: run `sudo jess setup-code` once Jess runs.")
    return code.code == 0


def dry_run(session: Session, facts: Facts) -> int:
    """List what a real run would offer and change; change nothing, ask nothing."""
    lines = [line for finding_lines in _dry_review(session, facts) for line in finding_lines]
    lines += describe(layout.changes(session.machine, session.options.root))
    lines += _dry_image(session, facts)
    login = session.machine.environ("SUDO_USER")
    if login and login != "root" and login not in session.machine.group_members(layout.GROUP):
        lines.append(f"  - Offer to add {login} to the {layout.GROUP} group")
    if ssh_state(facts).exposure is Exposure.OPEN:
        lines.append("  - Offer to close SSH to the internet, once you confirm you can log in over Tailscale")
    session.say("Dry run: nothing was changed.")
    session.say("\n".join(["It would:", *lines]) if lines else "Nothing would change.")
    return 0


def _dry_review(session: Session, facts: Facts) -> list[list[str]]:
    """The fixes a real run would offer, unless told to decline them all, and Tailscale's sign-in."""
    fstab = session.machine.read_text(Path("/etc/fstab")) or ""
    offers = [
        [f"  - Offer: {f.question}", *(f"  {line}" for line in describe(f.actions))]
        for f in review(facts, fstab)
        if f.fixable and not session.options.decline_fixes
    ]
    if not facts.tailscale.signed_in:
        offers.append(["  - Offer to sign in to Tailscale"])
    return offers


def _dry_image(session: Session, facts: Facts) -> list[str]:
    options, machine, root = session.options, session.machine, session.options.root
    pending = [
        f"  - Pull {options.repository}:{options.version} if it isn't here, and check its signature",
        "  - Write config/.env, and config/compose.yaml and the files it mounts where they differ from the image's",
        f"  - Install the host tools {options.version} in {host_tools.HOST_TOOLS / options.version}, if they aren't",
        "  - Start Jess, unless it already runs as it should",
        "  - Serve the app over HTTPS on the tailnet, unless it already is",
        "  - Write and turn on the systemd units of the updater, of going back to a time, of browsing from home and of the monthly restore test, unless they already are",
    ]
    if facts.docker is not Tool.WORKS or not facts.tailscale.signed_in:
        return pending
    digest = release.local_digest(machine, options.repository, options.version)
    current = layout.env_values(machine, root).get("JESS_IMAGE")
    installed = (
        digest is not None
        and current == f"{options.repository}@{digest}"
        and not host_tools.link(machine, options.version)
        and machine.path_info(host_tools.executable(options.version)) is not None
        and stack.running(machine, root)
        and tailnet.read_serve(machine).configured
        and not timer.actions(machine, root, layout.env_values(machine, root).get(timer.SETTING))
        and not unit.actions(machine, root)
        and not home_route_unit.actions(machine, root)
        and not restore_test_unit.actions(machine, root)
    )
    return [] if installed else pending
