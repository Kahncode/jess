"""Jess itself: its user and folders, the verified image, its files, the stack, and the app on the tailnet."""

from pathlib import Path
from typing import TYPE_CHECKING

from jess_host.install import host_tools, layout, release, stack, tailnet
from jess_host.install.actions import Action, describe
from jess_host.install.machine import InstallError
from jess_host.install.review import review
from jess_host.install.server import Facts, Tool
from jess_host.install.ssh import Exposure, ssh_state
from jess_host.update import timer

if TYPE_CHECKING:
    from jess_host.install.run import Session

DEFAULT_APP_PORT = "8080"


def prepare(session: Session) -> list[Action]:
    """The user, group, folders and secrets: everything that doesn't depend on the image."""
    machine, root = session.machine, session.options.root
    account = layout.account(machine)
    ids = layout.ids(machine)
    return [*account, *layout.folders(machine, root, ids), *layout.secrets(machine, root, ids)]


def install_jess(session: Session, address: str) -> None:
    options, machine, root = session.options, session.machine, session.options.root
    session.say(f"Installing Jess {options.version} in {root}.")
    first = prepare(session)
    for line in describe(first):
        session.say(line)
    if not session.asker.confirm(f"Install Jess {options.version}?"):
        msg = "You chose not to install Jess"
        raise InstallError(msg)
    session.apply(layout.account(machine))
    ids = layout.ids(machine)
    session.apply([*layout.folders(machine, root, ids), *layout.secrets(machine, root, ids)])
    digest = release.pull(machine, options.repository, options.version)
    image = release.verified(options.repository, digest, session.verify)
    session.say(f"  - {image} is signed by Jess's release workflow.")
    with release.image_files(machine, image) as files:
        session.apply(stack.files(machine, root, files / "deploy"))
        session.apply(layout.env_file(machine, root, _env(ids, root, image, address)))
        session.apply(host_tools.install(machine, options.version, files))
    session.apply(host_tools.link(machine, options.version))
    if session.changes or not stack.running(machine, root):
        session.apply([stack.start(root)])
    _serve(session)
    session.apply(timer.actions(machine, root, layout.env_values(machine, root).get(timer.SETTING)))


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
    session.say("\nThe security self-check:")
    checked = session.machine.run(
        [str(host_tools.COMMAND), "doctor", "--security", "--root", str(session.options.root)], interactive=True
    )
    if not session.changes:
        session.say(f"\nNothing changed: Jess {session.options.version} was already installed as it should be.")
    session.say(f"\nJess is at {address(facts)}, from your devices on the tailnet.")
    # Printed by the command straight to the terminal: the installer never holds the code
    code = session.machine.run(
        [str(host_tools.COMMAND), "setup-code", "--root", str(session.options.root)], interactive=True
    )
    if code.code != 0:
        session.say("No setup code: run `sudo jess setup-code` once Jess runs.")
    if checked.code != 0:
        session.say("The self-check found a failure: fix it as it says, then run `sudo jess doctor --security`.")
        return 1
    return 0 if code.code == 0 else 1


def dry_run(session: Session, facts: Facts) -> int:
    """List what a real run would offer and change; change nothing, ask nothing."""
    lines = [line for finding_lines in _dry_review(session, facts) for line in finding_lines]
    lines += describe(prepare(session))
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
        "  - Write and turn on the updater's systemd service and timer, unless they already are",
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
    )
    return [] if installed else pending
