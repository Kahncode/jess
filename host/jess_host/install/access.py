"""After Jess runs: your login user in the `jess` group, and SSH closed to the internet once Tailscale works for you."""

from typing import TYPE_CHECKING

from jess_host.install import layout, ssh
from jess_host.install.actions import Run, describe
from jess_host.install.server import Facts

if TYPE_CHECKING:
    from jess_host.install.run import Session


def offer_group(session: Session) -> None:
    """The user who ran sudo joins the group, to read and edit the shared folders (tech §1.14)."""
    login = session.machine.environ("SUDO_USER")
    if not login or login == "root" or login in session.machine.group_members(layout.GROUP):
        return
    question = f"Add {login} to the {layout.GROUP} group, to read and edit Jess's shared folders?"
    if session.asker.confirm(question):
        session.apply(
            [Run(f"Add {login} to the {layout.GROUP} group", ("usermod", "--append", "--groups", layout.GROUP, login))]
        )
        session.say(f"  {login} gets the group at their next login.")


def offer_ssh(session: Session, facts: Facts) -> None:
    """
    Close SSH to the internet: offered only after you said, from a second session, that you can log in over Tailscale.

    Neither question is ever answered by `--yes`, nor without a person at the terminal.
    """
    state = ssh.ssh_state(facts)
    if state.exposure is not ssh.Exposure.OPEN:
        return
    login = session.machine.environ("SUDO_USER") or "<you>"
    session.say(
        "\nSSH is open to the internet. Before closing it, check that you can still reach this server without it:\n"
        f"open a second terminal on your own device, on the tailnet, and run `ssh {login}@{facts.tailscale.dns_name}`."
    )
    if not session.asker.confirm("Did logging in over Tailscale work, from that second session?", automatic=False):
        session.say("SSH stays open. Run the installer again to close it once Tailscale access works.")
        return
    actions = ssh.close(state, facts.ssh_ports)
    for line in describe(actions):
        session.say(line)
    if session.asker.confirm("Close SSH to the internet now?", automatic=False):
        session.apply(actions)
        session.say("SSH now answers over the tailnet only. Keep this session open until you have logged in again.")
