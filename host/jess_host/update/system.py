"""The real `Instance`: Docker and Compose, the admin API, the registry and the file system. Run as root."""

import json
import os
import shutil
import sys
import syslog
import time
from pathlib import Path
from typing import TextIO

from jess_host.image_signature import verify_image
from jess_host.install import host_tools, layout, part_images, release, release_note, stack
from jess_host.install.actions import Action, apply_all
from jess_host.install.machine import InstallError
from jess_host.install.system import SystemMachine
from jess_host.update import api, config_folder, database, folders, registry, vault_file
from jess_host.update.context import updates_folder
from jess_host.update.images import parse_images, unused_parts
from jess_host.update.ports import Answer, Checked, Disk, Health, LocalImage, Mode, PauseStatus, Release, UpdateError
from jess_host.update.state import timestamp

PROJECT = "jess"
VERSION_LABEL = "org.opencontainers.image.version"
DEFAULT_APP_PORT, DEFAULT_ADMIN_PORT = 8080, 8081


def _signed(repository: str, digest: str) -> None:
    verify_image(digest, image=repository)


class SystemInstance:
    def __init__(self, root: Path, out: TextIO = sys.stdout) -> None:
        self._root = root
        self.machine = SystemMachine()
        self.out = out
        env = layout.env_values(self.machine, root)
        self.app_port = int(env.get("JESS_APP_PORT") or DEFAULT_APP_PORT)
        admin_port = int(env.get("JESS_ADMIN_PORT") or DEFAULT_ADMIN_PORT)
        self.admin = api.Admin(admin_port, root / "config" / "secrets" / "updater_token")
        self.updates_api = api.Updates(self.admin)
        # Under systemd, the output already goes to the journal; by hand, the updater writes there itself
        self.under_journal = "JOURNAL_STREAM" in os.environ

    @property
    def root(self) -> Path:
        return self._root

    @property
    def updates(self) -> Path:
        return updates_folder(self._root)

    def _apply(self, actions: list[Action]) -> None:
        try:
            apply_all(actions, self.machine, lambda _line: None)
        except InstallError as error:
            raise UpdateError(str(error)) from error

    def _command(self, *argv: str) -> str:
        completed = self.machine.run(argv)
        if completed.code != 0:
            lines = (completed.stderr or completed.stdout).strip().splitlines() or ["no message"]
            msg = f"`{' '.join(argv[:3])}` failed: {lines[-1]}"
            raise UpdateError(msg)
        return completed.stdout

    # The releases
    def current(self) -> Release:
        image = layout.env_values(self.machine, self._root).get("JESS_IMAGE", "")
        if "@sha256:" not in image:
            msg = f"config/.env names no image by digest ({image!r}): install Jess with `jess install`"
            raise UpdateError(msg)
        label = "{{index .Config.Labels " + json.dumps(VERSION_LABEL) + "}}"
        version = self._command("docker", "image", "inspect", "--format", label, image).strip()
        return Release(version, image)

    def tags(self, repository: str) -> list[str]:
        return registry.tags(repository)

    def pull(self, repository: str, version: str) -> Release:
        try:
            return Release(version, f"{repository}@{release.pull(self.machine, repository, version)}")
        except InstallError as error:
            raise UpdateError(str(error)) from error

    def verify(self, target: Release) -> None:
        digest = target.image.partition("@")[2]
        try:
            release.verified(target.repository, digest, _signed)
        except InstallError as error:
            raise UpdateError(str(error)) from error

    def stage(self, target: Release) -> None:
        staged = self.updates / "releases" / target.version
        try:
            with release.image_files(self.machine, target.image) as files:
                compose = (files / "deploy" / "compose.yaml").read_text(encoding="utf-8")
                part_images.fetch(self.machine, compose, _signed)
                shutil.rmtree(staged, ignore_errors=True)
                staged.mkdir(mode=0o700, parents=True)
                shutil.copytree(files / "deploy", staged / "deploy")
                self._apply(host_tools.install(self.machine, target.version, files))
        except (InstallError, OSError) as error:
            raise UpdateError(str(error)) from error

    def notes(self, target: Release) -> str:
        try:
            with release.image_files(self.machine, target.image, (release.NOTES_FILE,)) as files:
                return (files / release.NOTES_FILE).read_text(encoding="utf-8", errors="replace")
        except (InstallError, OSError) as error:
            raise UpdateError(str(error)) from error

    def disk(self) -> Disk:
        docker_root = Path(self._command("docker", "info", "--format", "{{.DockerRootDir}}").strip() or "/")
        size = self._command("du", "--summarize", "--bytes", str(self._root / "db")).split()
        return Disk(
            snapshot_free=self.machine.disk_usage(self.updates)[1],
            docker_free=self.machine.disk_usage(docker_root)[1],
            database_size=int(size[0]) if size and size[0].isdigit() else 0,
        )

    # The folders and the self-check
    def repair_folders(self) -> list[str]:
        return folders.repair(self.machine, self._root)

    def apply_layout(self, version: str) -> list[str]:
        command = host_tools.executable(version)
        return self._command(str(command), "layout", "--root", str(self._root)).splitlines()

    def doctor(self, version: str) -> dict[str, Checked]:
        command = host_tools.executable(version)
        completed = self.machine.run([str(command), "doctor", "--security", "--json", "--root", str(self._root)])
        try:
            report = json.loads(completed.stdout)
            found = report["results"]
            return {
                str(each["id"]): Checked(str(each["status"]), str(each["message"]), bool(each["made"]))
                for each in found
            }
        except (ValueError, KeyError, TypeError) as error:
            reason = (completed.stderr.strip().splitlines() or [f"exit code {completed.code}"])[-1]
            msg = f"`{command} doctor` gave no results: {reason}"
            raise UpdateError(msg) from error

    # The pause
    def pause_status(self) -> PauseStatus:
        return self.admin.status()

    def drain(self) -> None:
        self.admin.call("POST", "/drain")

    def interrupt(self) -> int:
        return int(self.admin.call("POST", "/interrupt").get("interrupted_jobs", 0))

    def read_only(self) -> None:
        self.admin.call("POST", "/read-only")

    def resume(self) -> None:
        self.admin.call("POST", "/resume")

    # Updates that ask first, and the results
    def update_mode(self) -> Mode:
        return self.updates_api.mode()

    def offer(self, target: Release, running: str, notes: str) -> None:
        self.updates_api.offer(target, running, notes)

    def answer(self, target: Release) -> Answer | None:
        return self.updates_api.answer(target)

    def report(self, result: dict[str, str | None]) -> None:
        self.updates_api.report(result)

    def report_self_check(self, result: dict[str, object]) -> None:
        self.admin.call("POST", "/self-check/results", result)

    # The snapshot
    def dump_database(self, path: Path) -> None:
        database.dump(self._root, path)

    def check_dump(self, path: Path) -> None:
        database.check(self._root, path)

    def copy_config(self, folder: Path) -> None:
        config_folder.copy(self._root, folder, self._command)

    def copy_vault(self, folder: Path) -> None:
        vault_file.copy(self._root, folder)

    # The stack
    def install_release(self, target: Release) -> None:
        deploy = self.updates / "releases" / target.version / "deploy"
        if not deploy.is_dir():
            msg = f"{target.version}'s Compose file isn't staged in {deploy}"
            raise UpdateError(msg)
        self._apply(
            [
                *stack.files(self.machine, self._root, deploy),
                *layout.env_file(self.machine, self._root, {"JESS_IMAGE": target.image}),
                *release_note.actions(self.machine, self._root, target.version, timestamp(self.now())),
            ]
        )

    def restore_config(self, folder: Path) -> None:
        config_folder.restore(self._root, folder, self._command)

    def restore_vault(self, folder: Path) -> None:
        try:
            vault_file.restore(self._root, folder)
        except OSError as error:
            msg = f"The vault can't be restored: {error}"
            raise UpdateError(msg) from error

    def start(self) -> None:
        self._apply([stack.start(self._root)])

    def start_database(self) -> None:
        self._command(*stack.compose(self._root, "up", "--detach", "--wait", "postgres"))

    def restore_database(self, path: Path) -> None:
        database.restore(self._root, path)

    def stop(self) -> None:
        """Remove the stack's containers. With a Compose file that doesn't work, by their project's label."""
        # With the profile named: a container of the home route is removed even if config/.env no longer has it
        if self.machine.run(stack.compose(self._root, "--profile", stack.HOME_ROUTE, "down")).code == 0:
            return
        listed = self._command(
            "docker", "ps", "--all", "--quiet", "--filter", f"label=com.docker.compose.project={PROJECT}"
        )
        if listed.split():
            self._command("docker", "rm", "--force", *listed.split())

    def health(self) -> Health:
        return api.health(self.app_port)

    def link_tools(self, version: str) -> None:
        self._apply(host_tools.link(self.machine, version))

    # Cleanup
    def images(self, repository: str) -> list[LocalImage]:
        # Filtered by the repository: no other image is ever listed, so none is ever removed
        listed = self._command("docker", "image", "ls", "--digests", "--no-trunc", "--format", "{{json .}}", repository)
        return parse_images(listed, repository)

    def unused_part_images(self, kept: list[Release]) -> list[str]:
        try:
            return unused_parts(self.machine, kept, self.images)
        except InstallError as error:
            raise UpdateError(str(error)) from error

    def remove_image(self, reference: str) -> None:
        # Removing an image's last tag takes its digest reference with it, so the next one may be gone already
        try:
            self._command("docker", "image", "rm", reference)
        except UpdateError as error:
            if "No such image" not in str(error):
                raise

    def tool_versions(self) -> list[str]:
        folder = host_tools.HOST_TOOLS
        found = sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []
        return [name for name in found if release.VERSION.fullmatch(name)]

    def remove_tools(self, version: str) -> None:
        if self.machine.readlink(host_tools.COMMAND) == host_tools.executable(version):
            msg = f"the host tools {version} are the ones in use"
            raise UpdateError(msg)
        shutil.rmtree(host_tools.HOST_TOOLS / release.check_version(version))

    def remove_staged(self, version: str) -> None:
        shutil.rmtree(self.updates / "releases" / Path(version).name, ignore_errors=True)

    def remove_snapshot(self, name: str) -> None:
        shutil.rmtree(self.updates / "snapshots" / Path(name).name, ignore_errors=True)

    # Time and the journal
    def now(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def journal(self, message: str, *, error: bool = False) -> None:
        # Under systemd, a `<3>` prefix gives the line the error priority (SyslogLevelPrefix)
        prefix = ("<3>" if error else "<6>") if self.under_journal else ""
        self.out.write(f"{prefix}{message}\n")
        self.out.flush()
        if not self.under_journal:
            syslog.openlog("jess-update", 0, syslog.LOG_DAEMON)
            syslog.syslog(syslog.LOG_ERR if error else syslog.LOG_INFO, message)
