"""The packages the script library needs (D163): chosen, checked and installed in runs that reach the index alone."""

import os
import shutil
import sys
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from pydantic import HttpUrl
from sqlalchemy import insert, text

from jess.commands.library import installing, published
from jess.commands.library.installing import installed, vet, with_packages
from jess.commands.library.published import (
    PackageRefusedError,
    VulnerableError,
)
from jess.commands.library.recorded import Library
from jess.commands.secrets.client import SecretsClient
from jess.commands.upkeep.newer import newer_packages
from jess.commands.workspaces import packages as store
from jess.db.database import Database
from jess.db.models import User
from jess.db.user import set_user
from jess.jobs import Work
from jess.library import checks
from jess.library.bench import Bench
from jess.library.tree import LOCK, PROJECT, Tree
from jess.sandbox.client import Ended, Program
from jess.settings import JessSettings, SecretsSettings
from jess_sandbox import asked, confine
from jess_secrets.egress.keys import CA_CERTIFICATE
from shared.egress_contract import Egress, Reach, StartEgress
from shared.forward_contract import RevokeRun, RunLease
from tests.code_desk import CodeDesk, code_desk
from tests.egress_bench import USER, egress_bench
from tests.fake_index import ADDRESS, HOST, TOKEN, FakeIndex, fake_index
from tests.secrets_service import TOKEN as SECRETS_TOKEN

_PROJECT = """[project]
name = "library"
version = "0"
requires-python = ">=3.14"
dependencies = [
    "pydantic>=2",
]
"""


def library(*needs: str, was: Tree | None = None) -> dict[str, bytes]:
    """One script that needs these, on a project without a package yet, or on the one there `was`."""
    script = f'"""Rates."""\n\nfrom library.needs import Needs\n\nNEEDS = Needs(packages={needs!r})\n'
    before = dict(was) if was else {PROJECT: _PROJECT.encode(), LOCK: b"version = 1\nrequires-python = '>=3.14'\n"}
    return before | {"library/scripts/rates.py": script.encode()}


class FakeSecrets:
    """What `secrets` is asked for a run's way out, until it is told the run ended."""

    def __init__(self) -> None:
        self.asked: list[StartEgress] = []
        self.over: list[RevokeRun] = []

    def for_run(self, lease: object) -> FakeSecrets:  # noqa: ARG002
        return self

    def outside_run(self) -> FakeSecrets:
        return self

    async def start_egress(self, asked: StartEgress) -> Egress:
        self.asked.append(asked)
        return Egress(token=TOKEN, placeholders={})

    async def renew_egress(self, lease: RunLease) -> None:
        pass

    async def revoke_run(self, run: RevokeRun) -> None:
        self.over.append(run)


@dataclass(frozen=True)
class Watched(Bench):
    programs: list[Program] = field(default_factory=list)

    async def run(self, program: Program) -> Ended:
        self.programs.append(program)
        return await super().run(program)


@dataclass
class Packages:
    code: CodeDesk
    bench: Watched
    secrets: FakeSecrets
    index: FakeIndex

    async def runs(self) -> list[Any]:
        async with self.code.work.transaction() as session:
            query = "SELECT id, kind, trigger, grants, status, result FROM runs WHERE id <> :id ORDER BY id"
            return list((await session.execute(text(query), {"id": self.bench.run_id})).all())


@pytest.fixture(autouse=True)
def _on_this_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests' Python and uv, and room for processes: without a user namespace, all those of this user count."""
    monkeypatch.setattr(checks, "PYTHON", sys.executable)
    # The sandbox's image has uv on a run's PATH. This machine may have it elsewhere, as CI's does
    uv = shutil.which("uv")
    assert uv, "uv isn't on the PATH"
    path = os.pathsep.join((confine.ENVIRONMENT["PATH"], str(Path(uv).parent)))
    monkeypatch.setitem(confine.ENVIRONMENT, "PATH", path)
    monkeypatch.setattr(asked, "MOST", replace(asked.MOST, processes=5000))
    monkeypatch.setattr(installing, "LIMITS", replace(installing.LIMITS, processes=5000))


@pytest.fixture
def index(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeIndex]:
    monkeypatch.setattr(published, "INDEX", ADDRESS)
    monkeypatch.setattr(published, "HOSTS", (HOST,))
    with fake_index() as ready:
        ready.publish("pydantic", "2.14.0")
        yield ready


@pytest.fixture
async def packages(  # noqa: PLR0913, PLR0917 - what stands around it
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    index: FakeIndex,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Packages]:
    secrets: Any = FakeSecrets()
    async with (
        code_desk(
            settings, Work(database, user_id), secrets, tmp_path, monkeypatch, proxy=("127.0.0.1", index.port)
        ) as code,
        code.run() as held,
    ):
        yield Packages(code, Watched(held.record, secrets, run_id=held.id), secrets, index)


async def test_a_package_is_locked_installed_once_and_again_when_it_is_gone(packages: Packages) -> None:
    packages.index.publish("rates", "1.0")
    assert await with_packages(packages.bench, library()) == library()
    tree = await with_packages(packages.bench, library("rates>=1"))
    assert b'"rates>=1",\n' in tree[PROJECT]
    assert packages.index.releases[-1].sha256.encode() in tree[LOCK]
    files = await installed(packages.bench, tree)
    # It comes with what the project itself needs, and is found where the checks and the scripts look
    looked = (
        "import sys; sys.path.insert(0, 'packages'); import rates, pydantic; print(rates.VERSION, pydantic.VERSION)"
    )
    ended = await packages.bench.run(Program((sys.executable, "-I", "-c", looked), files))
    assert ended.out == b"1.0 2.14.0\n", ended.err

    done = len(packages.bench.programs)
    assert await with_packages(packages.bench, tree) == tree
    assert await installed(packages.bench, tree) == files
    assert len(packages.bench.programs) == done
    # As after a restore, which has the lock and not the packages
    (kept,) = (packages.code.root / store.FOLDER).iterdir()
    kept.unlink()
    assert await installed(packages.bench, tree) == files
    assert len(packages.bench.programs) == done + 1

    # Nothing asks for it any more
    assert b"rates" not in (await with_packages(packages.bench, library(was=tree)))[LOCK]


async def test_a_run_that_installs_holds_nothing_and_reaches_the_index_alone(packages: Packages) -> None:
    packages.index.publish("rates", "1.0")
    given = {**library("rates"), "library/scripts/yours.py": b'SECRET = "yours"\n'}
    tree = await with_packages(packages.bench, given)
    await installed(packages.bench, tree)
    assert [set(each.files) for each in packages.bench.programs] == [{PROJECT, LOCK}] * 2
    assert not any(b"yours" in str(each).encode() for each in packages.bench.programs)
    assert not any(each.environment for each in packages.bench.programs)
    for each in packages.secrets.asked:
        assert (each.reach, each.hosts, each.keys, each.jess_tools) == (Reach.NAMED, [HOST], [], False)
    # A run of its own each time, over with its way out
    runs = await packages.runs()
    assert [tuple(each)[1:] for each in runs] == [("agent", "run", [], "finished", "silent")] * 2
    assert [each.id for each in runs] == [each.lease.run for each in packages.secrets.asked]
    assert [each.id for each in runs] == [each.run for each in packages.secrets.over]


async def test_a_version_under_a_week_old_is_left_for_an_older_one_or_refused(packages: Packages) -> None:
    packages.index.publish("rates", "1.0", days_ago=8)
    packages.index.publish("rates", "2.0", days_ago=3)
    tree = await with_packages(packages.bench, library("rates"))
    assert b"rates-1.0" in tree[LOCK]
    assert b"rates-2.0" not in tree[LOCK]
    with pytest.raises(PackageRefusedError):
        await with_packages(packages.bench, library("rates==2.0"))
    assert (await packages.runs())[-1].result == "failed"


async def test_a_package_with_a_known_vulnerability_is_refused_by_name(packages: Packages) -> None:
    hole = {"id": "PYSEC-2026-1", "fixed_in": ["1.1"], "withdrawn": None}
    packages.index.publish("rates", "1.0", hole=hole)
    with pytest.raises(VulnerableError, match=r"rates 1\.0.*PYSEC-2026-1.*1\.1"):
        await with_packages(packages.bench, library("rates"))
    packages.index.releases[-1].vulnerabilities = [hole | {"withdrawn": "2026-12-01T00:00:00Z"}]
    tree = await with_packages(packages.bench, library("rates"))
    # Found since: a lock you changed by hand is looked up too
    packages.index.releases[-1].vulnerabilities = [hole]
    with pytest.raises(VulnerableError):
        await vet(packages.bench, tree)


async def test_a_file_whose_hash_differs_is_never_installed(packages: Packages) -> None:
    packages.index.publish("rates", "1.0")
    tree = await with_packages(packages.bench, library("rates"))
    packages.index.spoiled = True
    with pytest.raises(PackageRefusedError, match=r"(?i)hash"):
        await installed(packages.bench, tree)
    assert not (packages.code.root / store.FOLDER).exists()


_TRIES = """import sys, urllib.request
try:
    [urllib.request.urlopen(each).read() for each in sys.argv[1].split()]
except OSError as error:
    sys.exit(str(error))
"""


async def test_through_the_real_proxy_no_other_host_answers_an_installation(
    settings: JessSettings, database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Skipped without the proxy's program (`tests/egress_bench.py`)."""
    outside = tmp_path / "way out é"
    outside.mkdir()
    with egress_bench(outside) as proxy:
        index, other = proxy.outside.at("api.example.com"), proxy.outside.at("other.example.org")
        async with database.transaction() as session:
            await set_user(session, USER)
            await session.execute(insert(User).values(id=USER))
        token_file = tmp_path / "secrets token"
        token_file.write_text(SECRETS_TOKEN, encoding="utf-8")
        url = HttpUrl(f"http://127.0.0.1:{proxy.secrets_port}")
        client = SecretsClient(SecretsSettings(url=url, token_file=token_file))
        around = {"proxy": ("127.0.0.1", proxy.proxy), "authority": proxy.folder / "sandbox" / CA_CERTIFICATE}
        monkeypatch.setattr(published, "HOSTS", (index,))
        # In the program's place, one that tries both
        monkeypatch.setattr(checks, "program", lambda _: _TRIES)
        monkeypatch.setattr(published, "INDEX", f"https://{index}/ https://{other}/")
        async with code_desk(settings, Work(database, USER), client, tmp_path, monkeypatch, **around) as desk:
            tree = {
                **library(),
                PROJECT: _PROJECT.replace("dependencies = [\n", 'dependencies = [\n    "rates",\n', 1).encode(),
                LOCK: b"",
            }
            with pytest.raises(PackageRefusedError, match="403"):
                await vet(Bench(desk.work, client), tree)
        await client.close()
        assert {each.host for each in proxy.outside.received} == {index}


async def test_the_weekly_upkeep_takes_the_newest_once_it_is_a_week_old_and_never_an_unsafe_one(
    packages: Packages,
) -> None:
    packages.index.publish("rates", "1.0")
    tree = await with_packages(packages.bench, library("rates>=1"))

    async def newer(tree: Tree) -> bytes | None:
        return await newer_packages(packages.bench, Library(in_use=dict(tree), folder=dict(tree), problems={}))

    assert await newer(tree) is None
    packages.index.publish("rates", "1.1")
    packages.index.publish("rates", "2.0", days_ago=1)
    lock = await newer(tree)
    assert lock is not None
    assert (b'version = "1.1"' in lock, b'version = "2.0"' in lock) == (True, False)
    assert await newer({**tree, LOCK: lock}) is None
    # The newest has a hole: the one in use stays
    packages.index.publish("rates", "1.2", hole={"id": "PYSEC-1", "fixed_in": []})
    assert await newer({**tree, LOCK: lock}) is None
