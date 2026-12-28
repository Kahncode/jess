"""The changes each fix of the review makes. Packages come from their makers' own apt repositories."""

from pathlib import Path

from jess_host.install.actions import Action, Download, File, Folder, Remove, Run
from jess_host.install.platforms import Platform

APT = (("DEBIAN_FRONTEND", "noninteractive"),)
APT_UPDATE = Run("Refresh the package lists", ("apt-get", "update"), APT)

# cosign checks the image's signature (D41); Debian and Ubuntu don't ship version 3, so the installer installs
# Sigstore's own package, pinned by its SHA-256 (from the release's cosign_checksums.txt)
COSIGN_VERSION = "3.1.7"
COSIGN_SHA256 = {
    "amd64": "65a67257b2916e20172687e38fdf4798eeab759c49c69eb6d767cb156121f196",
    "arm64": "c6c9b7d4038cfe1ef35bbbd399b6584b62dac7bce8c358addb9a5c6802398169",
}
DOWNLOADS = Path("/var/cache/jess")

SWAP_FILE = Path("/swapfile")
SWAP_SIZE = "2G"
FSTAB = Path("/etc/fstab")
AUTO_UPGRADES = Path("/etc/apt/apt.conf.d/20auto-upgrades")
TAILSCALE_PORT = "41641/udp"  # direct connections between tailnet devices, instead of through a relay


def install_packages(summary: str, *packages: str) -> Run:
    return Run(summary, ("apt-get", "install", "--yes", "--no-install-recommends", *packages), APT)


def docker(platform: Platform) -> list[Action]:
    """Docker Engine and its Compose plugin, from download.docker.com, as Docker's own instructions do."""
    base = f"https://download.docker.com/linux/{platform.distribution}"
    keyring = Path("/etc/apt/keyrings/docker.asc")
    source = f"deb [arch={platform.architecture} signed-by={keyring}] {base} {platform.codename} stable\n".encode()
    return [
        Folder("Create /etc/apt/keyrings", keyring.parent, 0, 0, 0o755),
        Download("Download Docker's package signing key", f"{base}/gpg", keyring),
        File("Add Docker's package repository", Path("/etc/apt/sources.list.d/docker.list"), source),
        APT_UPDATE,
        install_packages(
            "Install Docker Engine and Docker Compose",
            "docker-ce",
            "docker-ce-cli",
            "containerd.io",
            "docker-buildx-plugin",
            "docker-compose-plugin",
            # Without its parser, Docker confines no container
            "apparmor",
        ),
        Run("Start Docker, now and at every boot", ("systemctl", "enable", "--now", "docker")),
    ]


def tailscale(platform: Platform) -> list[Action]:
    """Tailscale from pkgs.tailscale.com, as Tailscale's own instructions do."""
    base = f"https://pkgs.tailscale.com/stable/{platform.distribution}"
    keyring = Path("/usr/share/keyrings/tailscale-archive-keyring.gpg")
    source = f"deb [signed-by={keyring}] {base} {platform.codename} main\n".encode()
    return [
        Download("Download Tailscale's package signing key", f"{base}/{platform.codename}.noarmor.gpg", keyring),
        File("Add Tailscale's package repository", Path("/etc/apt/sources.list.d/tailscale.list"), source),
        APT_UPDATE,
        install_packages("Install Tailscale", "tailscale"),
        Run("Start Tailscale, now and at every boot", ("systemctl", "enable", "--now", "tailscaled")),
    ]


def cosign(platform: Platform) -> list[Action]:
    name = f"cosign_{COSIGN_VERSION}_{platform.architecture}.deb"
    url = f"https://github.com/sigstore/cosign/releases/download/v{COSIGN_VERSION}/{name}"
    package = DOWNLOADS / name
    return [
        Folder(f"Create {DOWNLOADS}", DOWNLOADS, 0, 0, 0o700),
        Download(
            f"Download cosign {COSIGN_VERSION}, checking its SHA-256",
            url,
            package,
            COSIGN_SHA256[platform.architecture],
        ),
        install_packages(f"Install cosign {COSIGN_VERSION}", str(package)),
        Remove("Delete the downloaded package", package),
    ]


def firewall(*, ufw_installed: bool, ssh_ports: tuple[int, ...]) -> list[Action]:
    """ufw: nothing comes in but the tailnet, and SSH until you close it after checking Tailscale access."""
    actions: list[Action] = [] if ufw_installed else [install_packages("Install ufw", "ufw")]
    actions += [
        Run("Refuse incoming connections by default", ("ufw", "default", "deny", "incoming")),
        Run("Allow outgoing connections", ("ufw", "default", "allow", "outgoing")),
        Run("Allow everything that comes over the tailnet", ("ufw", "allow", "in", "on", "tailscale0")),
        Run("Allow Tailscale's direct connections", ("ufw", "allow", TAILSCALE_PORT)),
    ]
    actions += [Run(f"Keep SSH open on port {port} for now", ("ufw", "allow", f"{port}/tcp")) for port in ssh_ports]
    actions.append(Run("Turn the firewall on", ("ufw", "--force", "enable")))
    return actions


def security_updates() -> list[Action]:
    settings = b'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n'
    return [
        install_packages("Install unattended-upgrades", "unattended-upgrades"),
        File("Install security updates every day", AUTO_UPGRADES, settings),
    ]


def clock(*, can_ntp: bool) -> list[Action]:
    actions: list[Action] = [] if can_ntp else [install_packages("Install systemd-timesyncd", "systemd-timesyncd")]
    actions.append(Run("Keep the clock in sync", ("timedatectl", "set-ntp", "true")))
    return actions


def swap(fstab: str) -> list[Action]:
    entry = f"{SWAP_FILE} none swap sw 0 0\n"
    text = fstab if not fstab or fstab.endswith("\n") else fstab + "\n"
    return [
        Run(f"Create a {SWAP_SIZE} swap file, {SWAP_FILE}", ("fallocate", "--length", SWAP_SIZE, str(SWAP_FILE))),
        Run("Make it readable by root only", ("chmod", "600", str(SWAP_FILE))),
        Run("Format it as swap", ("mkswap", str(SWAP_FILE))),
        Run("Use it now", ("swapon", str(SWAP_FILE))),
        File("Use it at every boot", FSTAB, (text + entry).encode()),
    ]
