"""What the weekly tidying of the brain reads (tech §6.2): only what changed, a group at a time, and nothing left out unsaid."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.brain.facts import RememberFact
from jess.commands.brain.known import Confidence
from jess.commands.brain.paths import CORE_FACTS, PageKind
from jess.commands.tidying.looking import MOST_PAGES
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder, edit
from tests.conftest import ScratchDatabase
from tests.outside_desk import read_by_models
from tests.tidying_desk import MARTA, Tidying, disagree, tidied, tidying_desk

EMAIL, CALL = "Prefers email over calls", "Prefers a call for anything urgent"
PERSON, NOTE = PageKind.PERSON, PageKind.NOTE


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Tidying]:
    async with tidying_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_a_week_with_no_change_calls_no_model_and_the_core_facts_are_never_read(desk: Tidying) -> None:
    core = RememberFact(path=CORE_FACTS, text="Lives in Lisbon", confidence=Confidence.STATED)
    await desk.do(core, core.model_copy(update={"text": "Lives in Porto"}))
    await desk.page(PERSON, "Marta", EMAIL)
    # One page with one fact has nothing to compare
    await desk.sunday()
    await desk.do(RememberFact(path=MARTA, text=CALL, confidence=Confidence.INFERRED))
    await desk.sunday(tidied())
    await desk.sunday()
    assert "Lisbon" not in read_by_models(desk.jess.desk.outside.calls)

    # What failed waits for the next Sunday
    await desk.do(RememberFact(path=MARTA, text="Likes tea", confidence=Confidence.INFERRED))
    await desk.sunday(400)
    await desk.sunday(tidied())


async def test_a_link_is_given_only_with_every_page_it_may_mean(desk: Tidying) -> None:
    await desk.page(PERSON, "Marta Berg")
    await desk.page(NOTE, "Fair", text="With [[Marta]].")
    await desk.sunday(tidied())

    def both(told: str) -> Any:  # noqa: ANN401
        assert all(f"people/{name}.md" in told for name in ("Marta Berg", "Marta Lind"))
        assert "Link 1, on page" in told
        return tidied()

    await desk.page(PERSON, "Marta Lind")
    await desk.sunday(both)

    def too_many(told: str) -> Any:  # noqa: ANN401
        assert "leads nowhere" not in told
        return tidied()

    names = [f"Marta {each}" for each in ("Dahl", "Holm", "Vik")]
    for name in names:
        await desk.page(PERSON, name)
    await desk.sunday(*[too_many] * len(names))


async def test_a_page_changed_while_the_model_answers_is_read_the_next_sunday(desk: Tidying) -> None:
    await desk.page(PERSON, "Marta", EMAIL, "Likes tea")

    def meanwhile(_: str) -> Any:  # noqa: ANN401
        edit(desk.data / "brain" / MARTA, desk.files[MARTA] + f"- {CALL}\n")
        return tidied()

    await desk.sunday(meanwhile)
    await desk.sunday(disagree(EMAIL, CALL))
    assert len((await desk.read(MARTA))["conflicts"]) == 1
    await desk.sunday()


async def test_a_run_reads_one_group_of_pages(desk: Tidying) -> None:
    for name in ("Contoso", "Contoso Porto", "Contoso Ghent", "Contoso Oslo", "Contoso Rome", "Contoso Bern"):
        await desk.page(PageKind.COMPANY, name)
    await desk.page(PERSON, "Marta", EMAIL, CALL)

    def none(told: str) -> Any:  # noqa: ANN401
        assert told.count("\nPage ") + told.startswith("Page ") <= MOST_PAGES
        assert ("Contoso" in told) != (EMAIL in told)
        return tidied()

    models = desk.jess.desk.outside
    models.answer = tidied()
    await desk.sunday(*[none] * 3)
