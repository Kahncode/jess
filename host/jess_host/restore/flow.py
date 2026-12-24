"""
`jess restore`, in order (tech §2.8, level 3).

1. The server is reviewed, fixed and signed in, as `jess install` does.
2. Jess's user, folders, new secrets and image are put in place, and nothing starts.
3. The bucket says which release made the backups: another one than this command's stops here, naming the right command.
4. The vault, the files and the database are brought back, then Jess starts, on the tailnet.

Run again after a failure, it starts from the beginning, or from step 4's end once the database is in place. It never
touches a server where Jess is already.
"""

from collections.abc import Callable
from pathlib import Path

from jess_host.install import jess, stack
from jess_host.install.machine import InstallError
from jess_host.install.release import VERSION
from jess_host.install.run import Session, offer_access, prepare
from jess_host.restore.ports import Found, Release, Server
from jess_host.update.ports import UpdateError

SOURCE = "git+https://github.com/Kahncode/jess@v{version}#subdirectory=host"


def restore(session: Session, server: Server, ask_for_kit: Callable[[], str]) -> int:
    """Exit code: 0 when Jess runs with its last backup and the self-check passes, 1 otherwise."""
    try:
        return _restore(session, server, ask_for_kit)
    except (InstallError, UpdateError) as error:
        session.say(f"\nStopped: {error}")
        return 1


def _restore(session: Session, server: Server, ask_for_kit: Callable[[], str]) -> int:
    options = session.options
    platform, facts = prepare(session)
    address = jess.address(facts)
    found = server.found()
    if found is Found.JESS:
        msg = f"Jess is already in {options.root}: a restore is for a new server. To go back to an earlier time, use Jess's settings, under Backups"
        raise InstallError(msg)
    session.say(f"Bringing Jess {options.version} back in {options.root}.")
    session.say("The old server must be off: two of them would mix their backups in the bucket.")
    jess.place(session, address, "Is it off, and bring Jess back here?")
    if found is not Found.IN_PLACE:
        kit = ask_for_kit()
        server.begin()
        session.say("Looking in your bucket.")
        server.look(kit)
        _check_release(server.release(), options.version, options.root)
        session.say("Bringing back your database, your vault and your files. It can take a while.")
        server.bring_back(kit)
    made_at = server.release().address
    session.apply([stack.start(options.root)])
    server.resume()
    jess.open_to_tailnet(session)
    try:
        server.full_backup()
    except UpdateError as error:
        session.say(f"No full backup yet, until tonight's: {error}")
    server.end()
    offer_access(session, platform)
    checked = jess.self_check(session)
    session.say(f"\nJess is back, at {address}, with your last backup.")
    return 0 if _passkeys(session, address, made_at) and checked else 1


def _check_release(made_by: Release, version: str, root: Path) -> None:
    """A database is only ever opened by the release that wrote it: an older one can't, a newer one would change it."""
    if made_by.version == version:
        return
    if not VERSION.fullmatch(made_by.version):
        msg = "The bucket doesn't say which release made the backups"
        raise InstallError(msg)
    there = "" if str(root) == "/srv/jess" else f" --root '{root}'"
    source = SOURCE.format(version=made_by.version)
    msg = f"Jess {made_by.version} made these backups, and this command is {version}'s. Run:\n  sudo uvx --from '{source}' jess restore{there}"
    raise InstallError(msg)


def _passkeys(session: Session, address: str, made_at: str) -> bool:
    """They are bound to the address they were made at (tech §1.9)."""
    if made_at == address:
        session.say("Sign in with your passkey.")
        return True
    session.say(
        f"Your passkeys were made for another address, {made_at!r}, and don't work at this one. Create one with this "
        "code. Or give this server the old one's name in Tailscale, then run "
        f"`sudo jess install --release {session.options.version}`."
    )
    return jess.setup_code(session)
