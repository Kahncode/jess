"""The review of the server: what Jess finds, and the fix it offers for each gap (tech §1.9)."""

from dataclasses import dataclass, field
from enum import StrEnum

from jess_host.install import fixes
from jess_host.install.actions import Action
from jess_host.install.server import Facts, Tool
from jess_host.install.ssh import Exposure, ssh_state

GB = 1000**3
# The sizes of tech 07 (operating notes): 4 GB of memory is a tight minimum, 8 GB comfortable, about 40 GB of disk.
# A server reports a little less than its size (the kernel's reserve, the file system's own space): 10% leeway
MINIMUM_MEMORY = 4 * GB
COMFORTABLE_MEMORY = 8 * GB
MINIMUM_DISK = 40 * GB
LEEWAY = 0.9


class Status(StrEnum):
    OK = "ok"
    GAP = "gap"  # something the server lacks, with a fix when Jess can make it
    WARNING = "warning"  # worth knowing, nothing to fix here


@dataclass(frozen=True)
class Finding:
    id: str
    status: Status
    message: str
    question: str = ""  # the fix's question, when there is a fix
    actions: list[Action] = field(default_factory=list)

    @property
    def fixable(self) -> bool:
        return bool(self.actions)


def review(facts: Facts, fstab: str = "") -> list[Finding]:
    return [
        _docker(facts),
        _tailscale(facts),
        _cosign(facts),
        _firewall(facts),
        _ssh(facts),
        _updates(facts),
        _clock(facts),
        _swap(facts, fstab),
        _memory(facts),
        _disk(facts),
    ]


def _docker(facts: Facts) -> Finding:
    match facts.docker:
        case Tool.WORKS:
            return Finding("docker", Status.OK, f"{facts.docker_detail}: Jess uses it.")
        case Tool.MISSING:
            return Finding(
                "docker",
                Status.GAP,
                "Docker isn't installed.",
                "Install Docker from Docker's repository?",
                fixes.docker(facts.platform),
            )
        case Tool.BROKEN:
            return Finding(
                "docker",
                Status.GAP,
                f"Docker is installed but doesn't work: {facts.docker_detail}. "
                "Jess leaves your Docker as it is: fix it, then run the installer again.",
            )


def _tailscale(facts: Facts) -> Finding:
    tailscale = facts.tailscale
    if not tailscale.installed:
        return Finding(
            "tailscale",
            Status.GAP,
            "Tailscale isn't installed.",
            "Install Tailscale from Tailscale's repository?",
            fixes.tailscale(facts.platform),
        )
    if tailscale.signed_in:
        return Finding("tailscale", Status.OK, f"Tailscale is signed in, as {tailscale.dns_name}.")
    state = tailscale.state or "not answering"
    return Finding("tailscale", Status.GAP, f"Tailscale is installed but not signed in ({state}).")


def _cosign(facts: Facts) -> Finding:
    if facts.cosign_major is not None and facts.cosign_major >= 3:  # noqa: PLR2004 - the version the check needs
        return Finding("cosign", Status.OK, "cosign can check the image's signature.")
    found = "isn't installed" if facts.cosign_major is None else f"is version {facts.cosign_major}, not 3 or later"
    return Finding(
        "cosign",
        Status.GAP,
        f"cosign, which checks that the image comes from Jess's release workflow, {found}.",
        f"Install cosign {fixes.COSIGN_VERSION} from Sigstore's release?",
        fixes.cosign(facts.platform),
    )


def _firewall(facts: Facts) -> Finding:
    firewall = facts.firewall
    if firewall.kind == "firewalld":
        return Finding("firewall", Status.OK, "firewalld is on. Jess doesn't change its rules.")
    if firewall.kind == "ufw" and firewall.default_incoming in {"deny", "reject"}:
        return Finding("firewall", Status.OK, "The firewall (ufw) is on and refuses incoming connections by default.")
    found = "lets every incoming connection in" if firewall.kind == "ufw" else "is off"
    return Finding(
        "firewall",
        Status.GAP,
        f"The firewall {found}.",
        "Turn ufw on, letting in only the tailnet (and SSH, until you close it)?",
        fixes.firewall(ufw_installed=firewall.ufw_installed, ssh_ports=facts.ssh_ports),
    )


def _ssh(facts: Facts) -> Finding:
    ports = ", ".join(str(port) for port in facts.ssh_ports)
    match ssh_state(facts).exposure:
        case Exposure.CLOSED:
            return Finding("ssh", Status.OK, "SSH isn't reachable from the internet.")
        case Exposure.OPEN:
            message = f"SSH (port {ports}) is open to the internet. You can close it at the end, once you have checked that you can log in over Tailscale."
        case Exposure.NO_FIREWALL:
            message = f"SSH (port {ports}) is open to the internet, with no firewall. Turn the firewall on first; then the installer offers to close SSH, at the end."
        case Exposure.UNKNOWN:
            message = f"SSH listens on port {ports} beyond this server, and firewalld decides who reaches it. Jess doesn't change firewalld's rules: close it there once you can log in over Tailscale."
    return Finding("ssh", Status.GAP, message)


def _updates(facts: Facts) -> Finding:
    if facts.security_updates:
        return Finding("security-updates", Status.OK, "Security updates install automatically.")
    return Finding(
        "security-updates",
        Status.GAP,
        "Security updates don't install automatically.",
        "Install unattended-upgrades and turn it on?",
        fixes.security_updates(),
    )


def _clock(facts: Facts) -> Finding:
    if facts.clock_synced:
        return Finding("clock", Status.OK, "The clock is kept in sync.")
    return Finding(
        "clock",
        Status.GAP,
        "The clock isn't kept in sync: Jess plans your time by it.",
        "Turn time sync on?",
        fixes.clock(can_ntp=facts.can_ntp),
    )


def _swap(facts: Facts, fstab: str) -> Finding:
    if facts.swap_bytes > 0:
        return Finding("swap", Status.OK, f"Swap: {facts.swap_bytes / GB:.1f} GB.")
    if str(fixes.SWAP_FILE) in fstab:
        return Finding("swap", Status.GAP, f"No swap is on, though /etc/fstab names {fixes.SWAP_FILE}: check it.")
    return Finding(
        "swap",
        Status.GAP,
        "No swap: when memory runs out, a process is killed instead of slowing down.",
        f"Create a {fixes.SWAP_SIZE} swap file?",
        fixes.swap(fstab),
    )


def _memory(facts: Facts) -> Finding:
    size = f"{facts.memory_bytes / GB:.1f} GB of memory"
    if facts.memory_bytes < MINIMUM_MEMORY * LEEWAY:
        return Finding("memory", Status.WARNING, f"{size}: below the 4 GB Jess needs at least; 8 GB is comfortable.")
    if facts.memory_bytes < COMFORTABLE_MEMORY * LEEWAY:
        return Finding("memory", Status.WARNING, f"{size}: enough to start, tight later; 8 GB is comfortable.")
    return Finding("memory", Status.OK, f"{size}.")


def _disk(facts: Facts) -> Finding:
    size = f"{facts.disk_total / GB:.0f} GB of disk, {facts.disk_free / GB:.0f} GB free"
    if facts.disk_total < MINIMUM_DISK * LEEWAY:
        return Finding("disk", Status.WARNING, f"{size}: below the 40 GB to start with; backups and workspaces grow.")
    return Finding("disk", Status.OK, f"{size}.")
