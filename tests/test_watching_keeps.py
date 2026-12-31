"""What a run that read words from outside may keep in the library: a script that only watches (tech §3.3, D199)."""

from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.layer import Actor, execute
from jess.commands.library.changing import ClaimedChangeError
from jess.commands.watching.keeping import KeepWatch, is_only_a_watch
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.mcp_desk import mcp_desk
from tests.watch_desk import script


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(
        update={"data": DataSettings(root=data_folder(tmp_path / "dätä of"))}
    )


@pytest.mark.parametrize(
    ("path", "code"),
    [
        ("library/scripts/total.py", script()),
        ("library/shared/watch_it.py", script()),
        ("library/scripts/watch_it.py", script().replace("import re\n", "import re\nimport socket\n")),
        ("library/scripts/watch_it.py", script().replace("library.watching", "library.jess")),
        ("library/scripts/watch_it.py", script().replace("sees=found[0]", 'sees=open("/etc/hosts").read()')),
    ],
    ids=["another script", "a shared module", "the network", "a tool", "a file"],
)
async def test_words_from_outside_change_the_library_by_a_pure_watch_alone(  # noqa: PLR0913, PLR0917 - fixtures
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    path: str,
    code: str,
) -> None:
    assert is_only_a_watch({"library/scripts/watch_it.py": script()})
    assert not is_only_a_watch({"library/scripts/watch_it.py": script(), "pyproject.toml": ""})
    async with mcp_desk(settings, database, user_id, tmp_path) as service, service.effects.run(tainted=True) as held:
        work: Work = held.work(frozenset({KeepWatch.command}))
        async with work.transaction() as session:
            with pytest.raises(ClaimedChangeError):
                await execute(session, KeepWatch(files={path: code}, summary="tell"), actor=Actor.JESS)
