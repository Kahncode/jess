"""A person's page (features §16c, D146): made with the first thing to say, theirs alone, and one page once joined."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest
from httpx2 import AsyncClient

from jess.commands.brain.in_runs import RunAtWork
from jess.commands.brain.keeping import NewFact, keep_fact
from jess.commands.brain.pages import SeveralPeopleError
from jess.commands.brain.paths import PageKind
from jess.commands.injection.origins import outside_page_names, outside_people
from jess.commands.layer import Actor, execute
from jess.commands.people.from_mail import AddWritten, Written
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder, files, ok
from tests.conftest import ScratchDatabase, write_headers


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return data_folder(tmp_path)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


async def write(api: AsyncClient, method: str, route: str, **body: Any) -> Any:  # noqa: ANN401
    return ok(await api.request(method, f"/api{route}", json=body, headers=write_headers()))


async def _add(api: AsyncClient, name: str) -> str:
    return (await write(api, "POST", "/people", name=name))["value"]["id"]


async def test_the_first_fact_makes_the_page_of_the_only_one_of_that_name(
    api: AsyncClient, database: Database, user_id: UUID, data: Path
) -> None:
    marta = await _add(api, "Marta")
    assert files(data) == {}
    run = RunAtWork(uuid7(), tainted=False, chat_id=None)
    fact = NewFact(kind=PageKind.PERSON, name="Marta", text="Prefers email", source="a note")
    async with database.transaction(user_id=user_id) as session:
        await keep_fact(session, run, fact)
    (seen,) = ok(await api.get("/api/people"))
    assert (seen["id"], seen["page"]) == (marta, "people/Marta.md")

    # Another Marta: whose fact it is has to be said
    other = await _add(api, "Marta")
    async with database.transaction(user_id=user_id) as session:
        with pytest.raises(SeveralPeopleError):
            await keep_fact(session, run, fact.model_copy(update={"text": "Moves in March"}))
        await keep_fact(session, run, fact.model_copy(update={"text": "Moves in March", "person_id": UUID(other)}))
    pages = {each["id"]: each["page"] for each in ok(await api.get("/api/people"))}
    assert (pages[marta], b"Moves in March" in files(data)[pages[marta]]) == ("people/Marta.md", False)
    assert b"Moves in March" in files(data)[pages[other]]


async def test_joining_two_with_a_page_keeps_what_both_say_on_one(api: AsyncClient, data: Path) -> None:
    for kind, name, text in (
        ("person", "Marta", "Met in Ghent.\n"),
        ("person", "Marta Silva", "Likes tea.\n"),
        ("project", "Fair", "With [[Marta Silva]].\n"),
    ):
        await write(api, "POST", "/brain/pages", kind=kind, name=name, text=text)
    ids = {each["name"]: each["id"] for each in ok(await api.get("/api/people"))}
    await write(api, "PUT", f"/people/{ids['Marta Silva']}/keep-in-touch", every_days=42)
    before, people = files(data), ok(await api.get("/api/people"))

    joined = await write(api, "POST", f"/people/{ids['Marta']}/join", other_id=ids["Marta Silva"])

    after = files(data)
    assert after.keys() == {"people/Marta.md", "projects/Fair.md"}
    assert all(each in after["people/Marta.md"] for each in (b"Met in Ghent.", b"Likes tea."))
    assert b"[[Marta]]" in after["projects/Fair.md"]
    (one,) = ok(await api.get("/api/people"))
    assert (one["id"], one["keep_in_touch"]["every_days"]) == (ids["Marta"], 42)

    await write(api, "POST", f"/activity/{joined['change_set_id']}/undo")
    assert (files(data), ok(await api.get("/api/people"))) == (before, people)


async def test_joining_keeps_a_name_from_an_email_someone_elses_words(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    """Security: the page of the other comes with a name you never gave (tech §1.3)."""
    async with database.transaction(user_id=user_id) as session:
        written = Written(
            address="marta@contoso.example", name="Named in a header", at=datetime(2026, 11, 3, tzinfo=UTC)
        )
        await execute(session, AddWritten(people=(written,)), actor=Actor.JESS)
    (other,) = [each["id"] for each in ok(await api.get("/api/people"))]
    await write(api, "POST", f"/people/{other}/page")
    marta = await _add(api, "Marta")

    await write(api, "POST", f"/people/{marta}/join", other_id=other)

    async with database.transaction(user_id=user_id) as session:
        assert await outside_people(session) == {UUID(marta)}
        assert await outside_page_names(session) == {"people/Named in a header.md"}
