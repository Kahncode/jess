"""People and companies (features §16c; tech §1.5, §2.2; D139, D140, D146): with or without a page, and only you say who is known."""

import asyncio
import shutil
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute
from jess.commands.brain.recorded import settle
from jess.commands.layer import Command, OnlyYoursError
from jess.commands.people import addresses, hours
from jess.commands.people.addresses import AddAddress, ClaimAddress, ConfirmAddress, NewAddress, Whose
from jess.commands.people.hours import ClaimNotFoundError, ClaimPersonHours, ConfirmPersonHours, SetPersonHours
from jess.commands.people.views import Channel, read_person
from jess.commands.scheduling.opening import NewOpening, list_opening_hours
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder, ok
from tests.conftest import ScratchDatabase, write_headers
from tests.items import is_known, run

MARTA = "marta@example.com"
WEEKLY = [{"day": 0, "starts": "09:00:00", "ends": "17:00:00"}]
HOURS = {"time_zone": "America/New_York", "hours": {"weekly": WEEKLY, "dates": []}}


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return data_folder(tmp_path)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


async def write(api: AsyncClient, method: str, route: str, **body: Any) -> Any:  # noqa: ANN401
    return ok(await api.request(method, f"/api{route}", json=body or None, headers=write_headers()))


async def _with_page(api: AsyncClient, name: str) -> dict[str, Any]:
    person = (await write(api, "POST", "/people", name=name))["value"]["id"]
    return (await write(api, "POST", f"/people/{person}/page"))["value"]


async def _known(api: AsyncClient, name: str) -> tuple[str, str]:
    """A person with a page, an address, hours and a call. Their id, and the call's."""
    person = (await _with_page(api, name))["id"]
    await write(api, "POST", f"/people/{person}/addresses", channel="email", address=MARTA)
    await write(api, "PUT", f"/people/{person}/hours", **HOURS)
    space = (await write(api, "POST", "/spaces", name="Work"))["value"]["id"]
    call = (await write(api, "POST", "/items", title="Call them", space_id=space))["value"]["id"]
    await write(api, "PUT", f"/items/{call}/people", person_ids=[person], reach_people=True)
    return person, call


async def _is_with(api: AsyncClient, call: str) -> list[str]:
    return [each["name"] for each in ok(await api.get(f"/api/items/{call}"))["people"]]


async def test_a_person_and_their_page_are_added_renamed_and_deleted_as_one(api: AsyncClient, data: Path) -> None:
    person, call = await _known(api, "Marta")
    before = ok(await api.get(f"/api/people/{person}"))
    assert (data / "brain" / before["page"]).is_file()

    renamed = (await write(api, "PUT", f"/people/{person}/name", name="Marta Silva"))["value"]

    assert renamed == before | {"name": "Marta Silva", "page": "people/Marta Silva.md"}
    assert await _is_with(api, call) == ["Marta Silva"]
    assert not (data / "brain" / before["page"]).exists()

    company = (await write(api, "POST", "/companies", name="Contoso"))["value"]["id"]
    works = (await write(api, "PUT", f"/people/{person}/company", company_id=company))["value"]
    assert works["company"] == {"id": company, "name": "Contoso"}
    await write(api, "DELETE", f"/companies/{company}")
    assert ok(await api.get(f"/api/people/{person}")) == renamed

    gone = await write(api, "DELETE", f"/people/{person}")
    assert (ok(await api.get("/api/people")), await _is_with(api, call)) == ([], [])
    assert not (data / "brain" / renamed["page"]).exists()
    await write(api, "POST", f"/activity/{gone['change_set_id']}/undo")
    assert ok(await api.get(f"/api/people/{person}")) == renamed
    assert await _is_with(api, call) == ["Marta Silva"]


@pytest.mark.parametrize("text", [b"", b"Met at a fair in Ghent.\n"])
async def test_a_page_made_moved_or_deleted_by_hand_is_followed(
    api: AsyncClient, database: Database, user_id: UUID, data: Path, text: bytes
) -> None:
    async def names() -> list[str]:
        async with database.transaction(user_id=user_id) as session:
            await settle(session)
        return [each["name"] for each in ok(await api.get("/api/people"))]

    person, call = await _known(api, "Marta")
    before = ok(await api.get(f"/api/people/{person}"))
    folder = data / "brain" / "people"
    (folder / "Marta.md").write_bytes((folder / "Marta.md").read_bytes() + text)
    (folder / "Tom é.md").write_bytes(b"By hand\n")
    assert await names() == ["Marta", "Tom é"]

    (folder / "Marta.md").rename(folder / "Marta Silva.md")

    assert await names() == ["Marta Silva", "Tom é"]
    after = ok(await api.get(f"/api/people/{person}"))
    assert after == before | {"name": "Marta Silva", "page": "people/Marta Silva.md"}
    assert await _is_with(api, call) == ["Marta Silva"]

    (folder / "Tom é.md").unlink()
    assert await names() == ["Marta Silva"]


async def test_empty_pages_by_hand_copied_then_renamed_are_never_mixed_up(
    api: AsyncClient, database: Database, user_id: UUID, data: Path
) -> None:
    async def ids() -> dict[str, str]:
        async with database.transaction(user_id=user_id) as session:
            await settle(session)
        return {each["name"]: each["id"] for each in ok(await api.get("/api/people"))}

    folder = data / "brain" / "people"
    folder.mkdir()
    (folder / "Marta.md").write_bytes(b"")
    marta = (await ids())["Marta"]
    shutil.copy(folder / "Marta.md", folder / "Tom.md")
    both = await ids()
    assert both["Marta"] == marta

    (folder / "Marta.md").rename(folder / "Marta Silva.md")
    (folder / "Tom.md").rename(folder / "Tom é.md")

    assert await ids() == {"Marta Silva": marta, "Tom é": both["Tom"]}


async def test_a_save_that_drops_or_swaps_the_id_of_a_page_keeps_it(api: AsyncClient, data: Path) -> None:
    pages = [(await _with_page(api, name))["page"] for name in ("Marta", "Tom")]
    marta, tom = [ok(await api.get("/api/brain/page", params={"path": path})) for path in pages]

    for text in ("Hers\n", tom["text"]):
        version = ok(await api.get("/api/brain/page", params={"path": pages[0]}))["version"]
        await write(api, "PUT", "/brain/page", path=pages[0], text=text, base_version=version)
        assert marta["text"].splitlines()[2] in (data / "brain" / pages[0]).read_text("utf-8").splitlines()


async def test_files_older_than_the_database_after_a_restore_leave_the_brain_working(
    api: AsyncClient, data: Path, tmp_path: Path
) -> None:
    """The database comes back to its last change, the files to the night's bundle."""
    person, _ = await _known(api, "Marta")
    before = ok(await api.get(f"/api/people/{person}"))
    bundle = tmp_path / "bundle é"
    shutil.copytree(data, bundle)
    await write(api, "PUT", f"/people/{person}/name", name="Marta Silva")
    # Neither its file nor what it held is in the bundle
    await write(api, "POST", "/brain/pages", kind="person", name="Tom", text="New today")
    path = "people/Marta Silva.md"
    page = ok(await api.get("/api/brain/page", params={"path": path}))
    await write(api, "PUT", "/brain/page", path=path, text=f"{page['text']}Changed", base_version=page["version"])
    shutil.rmtree(data)
    shutil.copytree(bundle, data)

    await _with_page(api, "Ana")

    people = {each["name"]: each for each in ok(await api.get("/api/people"))}
    assert people.keys() == {"Ana", "Marta"}
    assert people["Marta"] == before


async def test_first_writes_at_once_never_add_hours_or_an_address_twice(api: AsyncClient) -> None:
    person = (await write(api, "POST", "/people", name="Marta"))["value"]["id"]
    company = (await write(api, "POST", "/companies", name="Contoso"))["value"]["id"]
    address = {"channel": "email", "address": MARTA}

    await asyncio.gather(
        *(write(api, "PUT", f"/people/{person}/hours", **HOURS) for _ in range(4)),
        *(write(api, "POST", f"/people/{person}/addresses", **address) for _ in range(4)),
        *(write(api, "POST", f"/companies/{company}/addresses", **address) for _ in range(4)),
    )

    assert len(ok(await api.get(f"/api/people/{person}"))["addresses"]) == 1
    assert len(ok(await api.get(f"/api/companies/{company}"))["addresses"]) == 1


async def test_what_someone_claims_is_never_known_until_you_confirm_it(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    """Security: an address or hours read from outside only wait, and Jess can't confirm them (tech §1.5)."""
    person = UUID((await write(api, "POST", "/people", name="Marta"))["value"]["id"])
    new, whose = NewAddress(channel=Channel.EMAIL, address=MARTA), Whose(person_id=person)
    opening = NewOpening.model_validate(HOURS)
    async with database.transaction(user_id=user_id) as session:
        claim = ClaimAddress(person_id=person, new=new, claimed_by="an email from Marta")
        address = (await execute(session, claim, actor=Actor.JESS)).value
        first = ClaimPersonHours(person_id=person, opening=opening, claimed_by="an email from Marta")
        older = (await execute(session, first, actor=Actor.JESS)).value.claimed_hours
        newer = (await execute(session, first, actor=Actor.JESS)).value.claimed_hours
    assert older is not None
    assert newer is not None

    async with database.transaction(user_id=user_id) as session:
        commands: list[Command[Any]] = [
            AddAddress(person_id=person, new=new),
            ConfirmAddress(address_id=address.id),
            SetPersonHours(person_id=person, opening=opening),
            ConfirmPersonHours(person_id=person, claim_id=newer.id),
        ]
        for command in commands:
            with pytest.raises(OnlyYoursError):
                await execute(session, command, actor=Actor.JESS)
        assert not await is_known(session, whose, Channel.EMAIL, MARTA)
        assert await list_opening_hours(session) == []
        assert (await read_person(session, person)).hours is None
        # What you confirm is what you saw
        with pytest.raises(ClaimNotFoundError):
            await run(session, ConfirmPersonHours(person_id=person, claim_id=older.id))

    await write(api, "POST", f"/addresses/{address.id}/confirm")
    seen = (await write(api, "POST", f"/people/{person}/hours/confirm", claim_id=str(newer.id)))["value"]

    assert (seen["hours"], seen["claimed_hours"]) == (HOURS, None)
    async with database.transaction(user_id=user_id) as session:
        assert await is_known(session, whose, Channel.EMAIL, MARTA.upper())
        assert [each.person_id for each in await list_opening_hours(session)] == [person]
        # Claimed again, it stays known
        again = await execute(session, claim, actor=Actor.JESS)
        assert again.value.claimed_by is None


async def test_an_address_and_hours_have_the_day_they_were_last_said(
    api: AsyncClient, database: Database, user_id: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    def on(day: int) -> str:
        async def today(_: AsyncSession) -> date:
            return date(2026, 11, day)

        for module in (addresses, hours):
            monkeypatch.setattr(module, "today", today)
        return f"2026-11-{day:02}"

    person = (await write(api, "POST", "/people", name="Marta"))["value"]["id"]
    claimed = on(3)
    new = NewAddress(channel=Channel.EMAIL, address=MARTA)
    claim = ClaimAddress(person_id=UUID(person), new=new, claimed_by="an email from Marta")
    async with database.transaction(user_id=user_id) as session:
        address = (await execute(session, claim, actor=Actor.JESS)).value
    first = (await write(api, "PUT", f"/people/{person}/hours", **HOURS))["value"]
    assert (first["addresses"][0]["said_on"], first["hours_said_on"]) == (claimed, claimed)

    confirmed = on(9)
    await write(api, "POST", f"/addresses/{address.id}/confirm")
    changed = await write(api, "PUT", f"/people/{person}/hours", **HOURS | {"time_zone": "Europe/Lisbon"})
    now = changed["value"]
    assert (now["addresses"][0]["said_on"], now["hours_said_on"]) == (confirmed, confirmed)

    await write(api, "POST", f"/activity/{changed['change_set_id']}/undo")
    assert ok(await api.get(f"/api/people/{person}"))["hours_said_on"] == claimed


async def test_two_people_of_the_same_name_stay_apart(
    api: AsyncClient, database: Database, user_id: UUID, data: Path
) -> None:
    person, call = await _known(api, "Marta")
    folder = data / "brain" / "people" / "Contoso"
    folder.mkdir()
    (folder / "Marta.md").write_bytes(b"Another one\n")
    async with database.transaction(user_id=user_id) as session:
        await settle(session)

    both = {each["id"]: each for each in ok(await api.get("/api/people"))}

    assert [each["name"] for each in both.values()] == ["Marta", "Marta"]
    other = both[next(each for each in both if each != person)]
    assert (other["addresses"], other["hours"]) == ([], None)
    assert [each["id"] for each in ok(await api.get(f"/api/items/{call}"))["people"]] == [person]
    async with database.transaction(user_id=user_id) as session:
        assert not await is_known(session, Whose(person_id=UUID(other["id"])), Channel.EMAIL, MARTA)
