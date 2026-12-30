"""`jess install` on a fake server: what it changes, what it never changes without a yes, and what it never shows."""

import io
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from install_fakes import DIGEST, IMAGE_FILES, REPOSITORY, UFW_ON, FakeMachine
from jess_host.doctor.facts import Listener, parse_env_file
from jess_host.image_signature import UntrustedImageError
from jess_host.install.run import Options, Session, install

ROOT = Path("/srv/jess é")
VERSION = "0.2.0"
SECRETS = (
    "db_owner_password",
    "db_app_password",
    "updater_token",
    "secrets_token",
    "brain_token",
    "sandbox_token",
    "egress_token",
)


@dataclass
class Answers:
    """A person's answers: `yes` to the questions --yes may answer, `person` to those only a person may."""

    yes: bool = True
    person: bool = False
    choice: int = 0
    key: str = ""
    asked: list[str] = field(default_factory=list)

    def confirm(self, question: str, *, automatic: bool = True) -> bool:
        self.asked.append(question)
        return self.yes if automatic else self.person

    def choose(self, question: str, options: object) -> int:  # noqa: ARG002
        return self.choice

    def secret(self, prompt: str) -> str:  # noqa: ARG002
        return self.key


def run(
    machine: FakeMachine,
    answers: Answers | None = None,
    *,
    fails: bool = False,
    version: str = VERSION,
    **options: object,
) -> tuple[int, str]:
    def verify(repository: str, digest: str) -> None:
        if fails:
            msg = f"no matching signatures for {repository}@{digest}"
            raise UntrustedImageError(msg)

    out = io.StringIO()
    session = Session(
        Options(root=ROOT, version=version, repository=REPOSITORY, **options),  # type: ignore[arg-type]
        machine,
        answers or Answers(),
        verify,
        out,
    )
    return install(session), out.getvalue()


def secret_values(machine: FakeMachine) -> dict[str, bytes]:
    return {name: machine.files[ROOT / "config" / "secrets" / name].content for name in SECRETS}


def every_gap() -> FakeMachine:
    """A bare server: nothing installed, no firewall, SSH open, no updates, no clock sync, no swap, little memory."""
    return FakeMachine(
        tools=set(),
        security_updates=False,
        clock_synced=False,
        meminfo="MemTotal: 2000000 kB\nSwapTotal: 0 kB\n",
        sockets=[Listener("0.0.0.0", 22, "sshd")],  # noqa: S104
    )


def test_installs_jess_with_the_owners_and_modes_of_the_spec() -> None:
    machine = FakeMachine()
    code, output = run(machine)
    assert code == 0, output
    jess = 990
    assert {
        name: machine.folders[ROOT / name]
        for name in (
            ".",
            "data",
            "backups",
            "backups/db",
            "backups/vault",
            "backups/data",
            "backups/sources",
            "captures",
            "sources",
            "imports",
            "workspaces",
            "index",
            "vault",
            "state",
            "state/home-exit",
            "db",
            "config",
            "config/vault-key",
            "config/secrets",
            "updates",
        )
    } == {
        ".": (jess, jess, 0o750),
        "data": (jess, jess, 0o2770),
        "backups": (jess, jess, 0o2770),
        "backups/db": (999, jess, 0o2750),
        "backups/vault": (jess, jess, 0o700),
        "backups/data": (jess, jess, 0o2770),
        "backups/sources": (jess, jess, 0o2770),
        "captures": (jess, jess, 0o2770),
        "sources": (jess, jess, 0o2770),
        "imports": (jess, jess, 0o2770),
        "workspaces": (jess, jess, 0o2770),
        "index": (jess, jess, 0o700),
        "vault": (jess, jess, 0o700),
        "state": (jess, jess, 0o750),
        "state/home-exit": (jess, jess, 0o700),
        "db": (999, 999, 0o700),
        "config": (0, jess, 0o750),
        "config/vault-key": (jess, jess, 0o700),
        "config/secrets": (0, 0, 0o700),
        "updates": (0, 0, 0o700),
    }
    secrets = {name: machine.files[ROOT / "config" / "secrets" / name] for name in SECRETS}
    assert {name: (file.uid, file.mode) for name, file in secrets.items()} == {
        "db_owner_password": (0, 0o444),
        "db_app_password": (0, 0o444),
        "updater_token": (jess, 0o400),
        "secrets_token": (jess, 0o400),
        "brain_token": (jess, 0o400),
        "sandbox_token": (0, 0o444),
        "egress_token": (jess, 0o400),
    }
    assert all(len(file.content) >= 16 for file in secrets.values())
    env = parse_env_file(machine.files[ROOT / "config" / ".env"].content.decode())
    assert (env["JESS_UID"], env["JESS_GID"], env["JESS_IMAGE"]) == ("990", "990", f"{REPOSITORY}@{DIGEST}")
    # Passkeys are bound to the address
    assert env["JESS_ADDRESS"] == "https://jess-host.example.ts.net"
    assert machine.files[ROOT / "config" / "compose.yaml"].content == IMAGE_FILES["deploy/compose.yaml"]
    assert machine.links[Path("/usr/local/bin/jess")] == Path(f"/opt/jess/{VERSION}/venv/bin/jess")
    assert machine.stack_up
    assert machine.serve["Web"] == {
        "jess-host.example.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8080"}}}
    }
    assert not [argv for argv in machine.commands if "funnel" in argv]
    # The updater runs nightly, and at every boot
    assert b"OnCalendar=" in machine.files[Path("/etc/systemd/system/jess-update.timer")].content
    assert ("systemctl", "enable", "jess-update.service") in machine.commands
    # The home route waits for you to ask, in the folder that `secrets` writes
    watching = machine.files[Path("/etc/systemd/system/jess-home-route.path")].content.decode()
    assert f"PathExists={ROOT / 'vault' / 'home-route.json'}\n" in watching
    assert ("systemctl", "enable", "jess-home-route.path") in machine.commands
    assert "COMPOSE_PROFILES" not in env
    assert ("/usr/local/bin/jess", "doctor", "--security", "--root", str(ROOT)) in machine.commands
    # Last, a setup code, printed by the command itself under the address
    assert machine.commands[-1] == ("/usr/local/bin/jess", "setup-code", "--root", str(ROOT))
    assert machine.members["jess"] == ["ana"]
    assert "https://jess-host.example.ts.net" in output


def test_a_second_run_changes_nothing_and_keeps_the_secrets() -> None:
    machine = FakeMachine()
    assert run(machine)[0] == 0
    before = secret_values(machine)
    # One secret's mode drifted: it is fixed, its value kept
    machine.files[ROOT / "config" / "secrets" / "updater_token"].mode = 0o644
    run(machine)
    assert machine.files[ROOT / "config" / "secrets" / "updater_token"].mode == 0o400
    machine.commands.clear()
    machine.writes.clear()
    code, output = run(machine)
    assert code == 0
    assert "Nothing changed" in output
    assert machine.writes == []
    # Only the container that copies the files out of the image, created and removed
    assert {argv[1] for argv in machine.mutating_commands()} == {"create", "cp", "rm"}
    assert secret_values(machine) == before


def test_dry_run_lists_the_changes_and_makes_none() -> None:
    machine = every_gap()
    code, output = run(machine, dry_run=True)
    assert code == 0
    assert (machine.mutating_commands(), machine.writes) == ([], [])
    assert "Install Docker" in output
    assert "Create the jess user" in output
    assert f"Generate {ROOT / 'config' / 'secrets' / 'updater_token'}" in output

    installed = FakeMachine()
    run(installed)
    installed.commands.clear()
    code, output = run(installed, dry_run=True)
    assert "Nothing would change." in output
    assert installed.mutating_commands() == []


def test_each_gap_is_reported_and_declining_every_fix_changes_nothing() -> None:
    machine = every_gap()
    answers = Answers(yes=False)
    code, output = run(machine, answers)
    assert code == 1
    review = output.split("\n\n")[1]
    for gap in ("docker", "tailscale", "cosign", "firewall", "ssh", "security-updates", "clock", "swap"):
        assert f"gap      {gap}:" in review
    assert "warning  memory:" in review
    assert len(answers.asked) == 7  # every fix offered: all but SSH, which waits for the firewall and Tailscale
    assert (machine.mutating_commands(), machine.writes) == ([], [])
    assert "Jess needs Docker that works" in output


@pytest.mark.parametrize("confirmed", [False, True])
def test_public_ssh_closes_only_once_tailscale_access_is_confirmed(confirmed: bool) -> None:  # noqa: FBT001
    machine = FakeMachine(
        ufw_status=UFW_ON + "22/tcp  ALLOW IN  Anywhere\n22/tcp (v6)  ALLOW IN  Anywhere (v6)\n",
        sockets=[Listener("0.0.0.0", 22, "sshd")],  # noqa: S104
    )
    run(machine, Answers(yes=True, person=confirmed))
    ufw = [argv for argv in machine.mutating_commands() if argv[0] == "ufw"]
    if confirmed:
        assert ufw == [
            ("ufw", "allow", "in", "on", "tailscale0", "to", "any", "port", "22", "proto", "tcp"),
            ("ufw", "delete", "allow", "22/tcp"),
        ]
    else:
        assert ufw == []


def test_an_image_that_fails_verification_is_never_started() -> None:
    machine = FakeMachine()
    code, output = run(machine, fails=True)
    assert code == 1
    assert "failed verification" in output
    assert not [argv for argv in machine.commands if argv[:2] in {("docker", "create"), ("docker", "run")}]
    assert not machine.stack_up
    assert "JESS_IMAGE" not in parse_env_file(machine.read_text(ROOT / "config" / ".env") or "")


@pytest.mark.parametrize(
    ("os_release", "arch"),
    [
        ('ID=debian\nVERSION_ID="11"\nVERSION_CODENAME=bullseye\n', "x86_64"),
        ('ID=ubuntu\nVERSION_ID="23.10"\nVERSION_CODENAME=mantic\n', "x86_64"),
        ('ID=fedora\nVERSION_ID="41"\n', "x86_64"),
        ('ID=ubuntu\nVERSION_ID="24.04"\nVERSION_CODENAME=noble\n', "riscv64"),
    ],
)
def test_an_unsupported_system_is_refused_before_anything_runs(os_release: str, arch: str) -> None:
    machine = FakeMachine(os_release=os_release, arch=arch)
    code, output = run(machine)
    assert code == 1
    assert "Ubuntu LTS" in output
    assert (machine.commands, machine.writes) == ([], [])


@pytest.mark.parametrize("version", ["../x", "1.0/../..", "0.2.0 --help", "latest", ""])
def test_a_release_that_isnt_a_version_is_refused_before_anything_runs(version: str) -> None:
    machine = FakeMachine()
    code, output = run(machine, version=version)
    assert code == 1
    assert "Not a release version" in output
    assert (machine.commands, machine.writes) == ([], [])


def test_no_secret_reaches_the_output_or_a_command_line() -> None:
    key = "tskey-auth-invented-0123456789"
    machine = FakeMachine(tailscale_state="NeedsLogin")
    code, output = run(machine, Answers(choice=1, key=key))
    assert code == 0
    assert ("tailscale", "up") in {argv[:2] for argv in machine.commands}
    shown = output + "\n".join(" ".join(argv) for argv in machine.commands)
    for secret in [key.encode(), *secret_values(machine).values()]:
        assert secret.decode() not in shown
    assert not [path for path in machine.files if path.name == "auth-key"]
