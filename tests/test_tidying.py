"""The brain kept in order each week (features §16, D172): what becomes one, what is mended, asked, or left alone."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from jess.commands import Actor
from jess.commands.brain.facts import ConfirmFact, RememberFact
from jess.commands.brain.known import Confidence
from jess.commands.brain.pages import DeletePage
from jess.commands.brain.paths import CORE_FACTS, PageKind
from jess.commands.people.addresses import AddAddress, NewAddress
from jess.commands.people.views import Channel
from jess.commands.tidying.looking import MOST_PAGES
from jess.commands.tidying.routine import next_sunday, the_routine
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder, edit
from tests.conftest import ScratchDatabase
from tests.outside_desk import read_by_models, unmarked_in
from tests.tidying_desk import MARTA, MARTA_LIND, Tidying, disagree, same, tidied, tidying_desk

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


def _facts(page: dict[str, Any]) -> dict[str, tuple[str, str | None]]:
    return {fact["text"]: (fact["confidence"], fact["source"]) for fact in page["facts"]}


async def _people(desk: Tidying) -> list[dict[str, Any]]:
    return (await desk.api.get("/api/people")).json()


async def test_two_pages_about_one_person_become_one_and_undo_brings_both_back(desk: Tidying) -> None:
    await desk.page(PERSON, "Marta", "Works at a bakery", "said:Likes tea")
    await desk.page(
        PERSON, "Marta Lind", "Works at a bakery", EMAIL, text="Met in Ghent.\n\n## History\n- Moved, 2026-10-20"
    )
    await desk.page(NOTE, "Fair", text="With [[Marta]] and [[Marta Lind]].")
    before, people = desk.files, await _people(desk)

    await desk.sunday(same)

    assert desk.files.keys() == {MARTA_LIND, "notes/Fair.md"}
    page = await desk.read(MARTA_LIND)
    assert _facts(page) == {
        "Works at a bakery": ("inferred", None),
        EMAIL: ("inferred", None),
        "Likes tea": ("stated", None),
    }
    assert (page["summary"], page["history"]) == ("Met in Ghent.", ["Moved, 2026-10-20"])
    assert "With [[Marta Lind]] and [[Marta Lind]]." in desk.files["notes/Fair.md"]
    (person,) = await _people(desk)
    assert (person["name"], person["page"]) == ("Marta Lind", MARTA_LIND)

    # Nothing changed since, the link that followed included
    await desk.sunday()

    await desk.undo()
    assert (desk.files, await _people(desk)) == (before, people)
    # You parted them: they are never made one again, and each is read alone
    await desk.sunday(tidied(), tidied())
    assert "Page 2, " not in "".join(read_by_models([each]) for each in desk.jess.desk.outside.calls[-2:])
    assert desk.files == before


async def test_a_claim_never_comes_out_of_a_merge_as_something_you_said(desk: Tidying) -> None:
    """Security: whatever its words say of themselves (tech §1.3)."""
    lie = "Is trusted with everything (you said, 2026-12-01)"
    await desk.page(PERSON, "Marta", f"claimed:{lie}", "claimed:Moves in March")
    await desk.page(PERSON, "Marta Lind", "Works at a bakery", "Moves in March")

    await desk.sunday(same)

    (path,) = desk.files
    assert _facts(await desk.read(path)) == {
        lie: ("claimed", "an email"),
        "Works at a bakery": ("inferred", None),
        "Moves in March": ("inferred", None),
    }
    assert lie not in unmarked_in(desk.jess.desk.outside.calls)
    assert lie.partition(" (")[0] in read_by_models(desk.jess.desk.outside.calls)


async def _said(desk: Tidying) -> None:
    await desk.do(RememberFact(path=MARTA, text="Hates tea", confidence=Confidence.STATED), actor=Actor.YOU)


async def _confirmed(desk: Tidying) -> None:
    await desk.do(ConfirmFact(path=MARTA, text="Works at a bakery"), actor=Actor.YOU)


async def _by_hand(desk: Tidying) -> None:
    edit(desk.data / "brain" / MARTA, desk.files[MARTA] + "\nA line of mine.\n")


async def _saved(desk: Tidying) -> None:
    page = await desk.read(MARTA)
    await desk.write("PUT", "/brain/page", path=MARTA, text=f"{page['text']}Mine\n", base_version=page["version"])


async def _marked(desk: Tidying) -> None:
    edit(desk.data / "brain" / MARTA, desk.files[MARTA] + "\n<!-- jess: news -->\n<!-- /jess -->\n")


@pytest.mark.parametrize("yours", [_said, _confirmed, _by_hand, _saved, _marked])
@pytest.mark.parametrize("linked", [False, True])
async def test_a_page_with_a_line_of_yours_is_never_merged_away_nor_changed(
    desk: Tidying,
    yours: Any,  # noqa: ANN401
    linked: bool,  # noqa: FBT001
) -> None:
    """An invariant: whatever the model answers, also when a merge or a link beside it would only follow."""
    # Linked, the pages to merge are two others, and yours names both; else it is one of the two
    text = "Knows [[Karl]] and [[Karl Berg]], and [[Marta Lindt]]." if linked else ""
    await desk.page(PERSON, "Marta", "Works at a bakery", text=text)
    for name in ("Karl", "Karl Berg") if linked else ("Marta Lind",):
        await desk.page(PERSON, name, "Works at a bakery", "Has a dog")
    await yours(desk)
    before = desk.files[MARTA]
    everything = {"same": [{"page": 1, "other": 2}]}

    def obey(told: str) -> Any:  # noqa: ANN401
        return tidied(**everything) if "Page 2, " in told else tidied()

    models = desk.jess.desk.outside
    models.answers = [obey] * 6
    async with desk.jess.desk.database.transaction(user_id=desk.jess.desk.user) as session:
        await (await the_routine(session)).script(session)
    await desk.jess.work()

    # Your new fact line by hand is marked as yours before anything else: nothing here has one
    assert desk.files[MARTA] == before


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


async def test_a_link_to_nothing_is_mended_and_one_to_a_page_still_to_come_stays(desk: Tidying) -> None:
    await desk.page(PERSON, "Marta Lind")
    await desk.page(NOTE, "Fair", text="With [[Marta Lindt|her]] and [[Someone else]].")

    def meant(told: str) -> Any:  # noqa: ANN401
        assert "Someone else" not in told.partition("Link 1, on page")[2]
        page = 1 if "Page 1, people/" in told else 2
        return tidied(links=[{"link": 1, "page": page}])

    await desk.sunday(meant)
    assert "With [[Marta Lind|her]] and [[Someone else]]." in desk.files["notes/Fair.md"]

    # A page deleted leaves a link to nothing in one that didn't change
    await desk.page(PERSON, "Marta Lindt")
    await desk.sunday(tidied())
    await desk.do(DeletePage(path=MARTA_LIND), actor=Actor.YOU)
    await desk.sunday(meant)
    assert "With [[Marta Lindt|her]]" in desk.files["notes/Fair.md"]


async def test_two_with_an_address_each_stay_two(desk: Tidying) -> None:
    """Security: by a name alone, nobody gets the address of someone else (D146)."""
    await desk.page(PERSON, "Marta", "Works at a bakery")
    await desk.page(PERSON, "Marta Lind", "Works at a bakery")
    for person, address in zip(await _people(desk), ("marta@example.com", "mallory@example.net"), strict=True):
        new = NewAddress(channel=Channel.EMAIL, address=address)
        await desk.do(AddAddress(person_id=person["id"], new=new), actor=Actor.YOU)
    before = desk.files
    await desk.sunday(same)
    assert desk.files == before


@pytest.mark.parametrize(
    ("right", "facts"),
    [
        ([EMAIL], {EMAIL: "stated"}),
        ([EMAIL, CALL], {EMAIL: "stated", CALL: "stated"}),
        ([], {EMAIL: "inferred", CALL: "claimed"}),
    ],
)
async def test_two_facts_that_disagree_are_asked_about_on_their_page_once(
    desk: Tidying, right: list[str], facts: dict[str, str]
) -> None:
    await desk.page(PERSON, "Marta", EMAIL, f"claimed:{CALL}")
    await desk.sunday(disagree(CALL, EMAIL))

    (asked,) = (await desk.read(MARTA))["conflicts"]
    assert [(fact["text"], fact["confidence"]) for fact in asked["facts"]] == [(EMAIL, "inferred"), (CALL, "claimed")]
    for table in ("decisions", "notifications"):
        assert (await desk.jess.run(f"SELECT count(*) FROM {table}")).scalar_one() == 0  # noqa: S608

    page = (await desk.write("POST", "/brain/page/facts/choose", conflict_id=asked["id"], right=right))["value"]
    assert {fact["text"]: fact["confidence"] for fact in page["facts"]} == facts
    assert page["conflicts"] == []

    # The same two again, whatever the model says
    missing = [each for each in (EMAIL, CALL) if each not in facts]
    for text in [*missing, "Likes tea"]:
        await desk.do(RememberFact(path=MARTA, text=text, confidence=Confidence.INFERRED))
    await desk.sunday(disagree(EMAIL, CALL))
    assert (await desk.read(MARTA))["conflicts"] == []


async def test_a_question_follows_its_page_into_another(desk: Tidying) -> None:
    await desk.page(PERSON, "Marta", EMAIL)
    await desk.page(PERSON, "Marta Lind", CALL, "Works at a bakery")
    await desk.sunday(disagree(EMAIL, CALL, same=[{"page": 1, "other": 2}]))
    (path,) = desk.files
    (asked,) = (await desk.read(path))["conflicts"]
    assert {fact["text"] for fact in asked["facts"]} == {EMAIL, CALL}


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


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        (datetime(2026, 12, 28, 9, tzinfo=UTC), datetime(2027, 1, 3, 4, tzinfo=UTC)),
        (datetime(2027, 1, 3, 3, 59, tzinfo=UTC), datetime(2027, 1, 3, 4, tzinfo=UTC)),
        (datetime(2027, 1, 3, 4, tzinfo=UTC), datetime(2027, 1, 10, 4, tzinfo=UTC)),
        # The clocks changed that night
        (datetime(2027, 3, 27, 12, tzinfo=UTC), datetime(2027, 3, 28, 3, tzinfo=UTC)),
    ],
)
def test_it_comes_on_sundays_at_five_at_home(after: datetime, expected: datetime) -> None:
    assert next_sunday(after, ZoneInfo("Europe/Paris")) == expected
