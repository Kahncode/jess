"""
A fake instance for the updater, with failures and a kill injected at any call.

Plain state that each call reads or changes, as Docker, the admin API and the system would.
"""

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from fake_releases import REPOSITORY, Checked, Image, key, self_check
from jess_host.update.ports import Answer, Disk, Health, LocalImage, Mode, Pause, PauseStatus, Release, UpdateError


class KilledError(BaseException):
    """The updater's process killed: no handler of the updater may catch it."""


@dataclass
class FakeInstance:
    root: Path
    registry: dict[str, Image]
    configured: str  # the release config/ names
    running: str | None = None  # the release whose containers run
    database_up: bool = True
    database: dict[str, object] = field(default_factory=lambda: {"data": ["an item"], "schema": "", "pause": "none"})
    vault: str = ""  # the release whose format the vault has: an older one can't open it
    folders: dict[str, int] = field(default_factory=dict)
    tools: set[str] = field(default_factory=set)
    link: str = ""
    pulled: set[str] = field(default_factory=set)
    parts: set[str] = field(default_factory=set)  # the brain's and the sandbox's images here
    failing_checks: set[str] = field(default_factory=set)  # failing before any update
    repairs: list[str] = field(default_factory=list)
    jobs_until: float = 0.0  # when the running jobs end
    free: int = 50 * 1024**3
    clock: float = 1_800_000_000.0
    fail: dict[str, str] = field(default_factory=dict)  # method → the error it raises
    corrupt_dump: bool = False
    kill_at: int | None = None
    booting: int = 0  # health polls before the stack Docker restarts at boot answers
    calls: int = 0
    journal_lines: list[str] = field(default_factory=list)
    trace: list[tuple[str, str]] = field(default_factory=list)  # each call, with the pause in the database then
    # Jess's side of updates that ask first: the mode, what was offered, the answers by image, the results it has
    mode: Mode = Mode.AUTO
    offered: list[str] = field(default_factory=list)  # images, in order
    answers: dict[str, Answer] = field(default_factory=dict)
    reported: dict[str, dict[str, str | None]] = field(default_factory=dict)  # by id
    self_checks: list[object] = field(default_factory=list)  # the failures of each, as told

    def __post_init__(self) -> None:
        self.running = self.running or self.configured
        self.database["schema"] = self.database["schema"] or self.configured
        self.vault = self.vault or self.configured
        self.tools |= {self.configured}
        self.link = self.link or self.configured
        self.pulled |= {self.configured}
        self.folders |= self.registry[self.configured].layout

    def step(self, name: str) -> None:
        self.calls += 1
        self.trace.append((name, str(self.database["pause"])))
        if self.kill_at is not None and self.calls == self.kill_at:
            raise KilledError(name)
        if name in self.fail:
            raise UpdateError(self.fail[name])

    def _api(self) -> None:
        if self.running is None or self.booting:
            msg = "the admin API doesn't answer"
            raise UpdateError(msg)

    # The releases
    def current(self) -> Release:
        return Release(self.configured, self.registry[self.configured].image)

    def tags(self, repository: str) -> list[str]:
        assert repository == REPOSITORY
        self.step("tags")
        return [*self.registry, "latest", "1.0.0-rc.1"]

    def pull(self, repository: str, version: str) -> Release:
        self.step("pull")
        self.pulled.add(version)
        return Release(version, f"{repository}@{self.registry[version].digest}")

    def verify(self, target: Release) -> None:
        self.step("verify")
        if not self.registry[target.version].signed:
            msg = "no matching signatures"
            raise UpdateError(msg)

    def stage(self, target: Release) -> None:
        self.step("stage")
        (self.root / "updates" / "releases" / target.version).mkdir(parents=True, exist_ok=True)
        self.tools.add(target.version)
        self.parts |= self.registry[target.version].parts

    def notes(self, target: Release) -> str:
        self.step("notes")
        return self.registry[target.version].notes

    def disk(self) -> Disk:
        return Disk(snapshot_free=self.free, docker_free=self.free, database_size=1024**3)

    def repair_folders(self) -> list[str]:
        self.folders |= self.registry[self.link].layout  # the running host tools' layout
        fixed, self.repairs = self.repairs, []
        return fixed

    def apply_layout(self, version: str) -> list[str]:
        self.step("apply_layout")
        assert version in self.tools
        before = dict(self.folders)
        self.folders |= self.registry[version].layout
        return [f"Create {name}" for name, mode in self.folders.items() if before.get(name) != mode]

    def doctor(self, version: str) -> dict[str, Checked]:
        self.step("doctor")
        assert version in self.tools
        return self_check(self.failing_checks | set(self.registry[version].doctor_failures))

    # The pause
    def pause_status(self) -> PauseStatus:
        self._api()
        running = 2 if self.clock < self.jobs_until else 0
        return PauseStatus(Pause(str(self.database["pause"])), running)

    def drain(self) -> None:
        self.step("drain")
        self._api()
        if self.database["pause"] == "none":
            self.database["pause"] = "draining"

    def interrupt(self) -> int:
        self.step("interrupt")
        self.jobs_until = self.clock
        return 2

    def read_only(self) -> None:
        self.step("read_only")
        self._api()
        self.database["pause"] = "read_only"

    def resume(self) -> None:
        self.step("resume")
        self._api()
        self.database["pause"] = "none"

    # Updates that ask first, and the results
    def update_mode(self) -> Mode:
        self.step("update_mode")
        self._api()
        return self.mode

    def offer(self, target: Release, running: str, notes: str) -> None:
        self.step("offer")
        self._api()
        assert running == self.configured
        assert notes
        if target.image not in self.offered:
            self.offered.append(target.image)

    def answer(self, target: Release) -> Answer | None:
        self.step("answer")
        self._api()
        assert target.image in self.offered
        return self.answers.get(target.image)

    def report(self, result: dict[str, str | None]) -> None:
        self.step("report")
        self._api()
        self.reported.setdefault(str(result["id"]), result)

    def report_self_check(self, result: dict[str, object]) -> None:
        self.step("report_self_check")
        self._api()
        self.self_checks.append(result["failures"])

    # The snapshot
    def dump_database(self, path: Path) -> None:
        self.step("dump_database")
        path.write_text("not a dump" if self.corrupt_dump else json.dumps(self.database), encoding="utf-8")

    def check_dump(self, path: Path) -> None:
        self.step("check_dump")
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except ValueError as error:
            msg = "pg_restore can't read the dump"
            raise UpdateError(msg) from error

    def copy_config(self, folder: Path) -> None:
        self.step("copy_config")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "release").write_text(self.configured, encoding="utf-8")

    def copy_vault(self, folder: Path) -> None:
        self.step("copy_vault")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "vault.db").write_text(self.vault, encoding="utf-8")

    # The stack
    def install_release(self, target: Release) -> None:
        self.step("install_release")
        self.configured = target.version

    def restore_config(self, folder: Path) -> None:
        self.step("restore_config")
        self.configured = (folder / "release").read_text(encoding="utf-8")

    def restore_vault(self, folder: Path) -> None:
        self.step("restore_vault")
        assert self.running is None, "the vault is restored while Jess is stopped"
        self.vault = (folder / "vault.db").read_text(encoding="utf-8")

    def start(self) -> None:
        self.step("start")
        self.database_up, self.booting = True, 0
        image, schema = self.registry[self.configured], str(self.database["schema"])
        if key(schema) > key(image.version) and self.registry[schema].breaks_previous:
            self.running = None
            msg = "migrate exited with code 1"
            raise UpdateError(msg)
        self.database["schema"] = max(schema, image.version, key=key)
        self.vault = max(self.vault, image.version, key=key)
        self.running = image.version
        if not image.layout.items() <= self.folders.items():
            msg = "invalid mount config: bind source path does not exist"
            raise UpdateError(msg)
        if not image.starts:
            msg = "container jess-api-1 is unhealthy"
            raise UpdateError(msg)

    def start_database(self) -> None:
        self.step("start_database")
        self.database_up = True

    def restore_database(self, path: Path) -> None:
        self.step("restore_database")
        assert self.database_up
        assert self.running is None, "the database is restored while Jess is stopped"
        self.database = json.loads(path.read_text(encoding="utf-8"))

    def stop(self) -> None:
        self.step("stop")
        self.running, self.database_up = None, False

    def health(self) -> Health:
        if self.booting or self.running is None:
            self.booting = max(0, self.booting - 1)
            return Health(None, ready=False, seconds_since_tick=None)
        image = self.registry[self.running]
        ready = image.ready and image.layout.items() <= self.folders.items()
        return Health(self.running, ready=ready, seconds_since_tick=0.0 if ready else None)

    def link_tools(self, version: str) -> None:
        self.step("link_tools")
        assert version in self.tools
        self.link = version

    # Cleanup
    def images(self, repository: str) -> list[LocalImage]:
        return [
            LocalImage(self.registry[version].digest, (f"{repository}:{version}",)) for version in sorted(self.pulled)
        ]

    def unused_part_images(self, kept: list[Release]) -> list[str]:
        return sorted(self.parts.difference(*(self.registry[release.version].parts for release in kept)))

    def remove_image(self, reference: str) -> None:
        self.step("remove_image")
        self.parts.discard(reference)
        self.pulled.discard(reference.rpartition(":")[2])

    def tool_versions(self) -> list[str]:
        return sorted(self.tools)

    def remove_tools(self, version: str) -> None:
        self.step("remove_tools")
        self.tools.discard(version)

    def remove_staged(self, version: str) -> None:
        shutil.rmtree(self.root / "updates" / "releases" / version)

    def remove_snapshot(self, name: str) -> None:
        self.step("remove_snapshot")
        shutil.rmtree(self.root / "updates" / "snapshots" / name, ignore_errors=True)

    # Time and the journal
    def now(self) -> float:
        return self.clock

    def sleep(self, seconds: float) -> None:
        self.clock += seconds

    def journal(self, message: str, *, error: bool = False) -> None:
        self.journal_lines.append(("error: " if error else "") + message)
