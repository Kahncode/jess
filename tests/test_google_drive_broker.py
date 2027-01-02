"""
What the broker of `secrets` lets out to Drive (tech §1.5, §5.1, D184): only what you chose, whatever `jess` asks.

Google itself would answer each request refused here: the sign-in allows all of Drive.
"""

import base64
import json
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx2
import pytest

from jess_secrets.crypto import new_key
from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.google.drive_limits import DriveChoices
from jess_secrets.google.drive_probe import probe as self_check
from jess_secrets.vault import Vault
from shared.drive_contract import DriveChoice, DriveSees, KeepDrive
from shared.sign_in_contract import SignedInAccount
from tests.fake_google.drive_api import FOLDER, FakeDrive
from tests.google_bench import USER, Bench

FILES = "https://www.googleapis.com/drive/v3/files"
DOCUMENT = "application/vnd.google-apps.document"
SHORTCUT = "application/vnd.google-apps.shortcut"
PICKED = DriveChoice(sees=DriveSees.FOLDERS, write=True, folders=("ski", "house"))
READS = ("", "?alt=media", "/export?mimeType=text%2Fplain")


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    # The widest permission, so that nothing below is refused by Google
    return Bench(Vault.open(tmp_path / "vault.db", new_key()), drive=DriveChoice(sees=DriveSees.ALL, write=True))


@pytest.fixture
async def account(bench: Bench) -> SignedInAccount:
    account = await bench.signed_in("1001")
    await choose(bench, account, PICKED)
    drive = drive_of(bench)
    for folder in ("ski", "house", "other"):
        drive.put(folder, folder.title(), kind=FOLDER)
    drive.put("cabins", "Cabins", kind=FOLDER, parents=("ski",))
    drive.put("cabin", "Cabin", content=b"The cabin sleeps six", parents=("cabins",))
    drive.put("plan", "Plan", kind=DOCUMENT, content=b"We leave on Friday", parents=("ski",))
    drive.put("salary", "Salary of the cabin owner", content=b"The cabin costs a lot", parents=("other",))
    drive.put("letter", "Letter", kind=DOCUMENT, content=b"Private", parents=("other",))
    bench.google.requests.clear()
    return account


def drive_of(bench: Bench) -> FakeDrive:
    return bench.google.accounts["1001"].drive


async def choose(bench: Bench, account: SignedInAccount, choice: DriveChoice) -> None:
    await bench.broker.keep_drive(KeepDrive(user=USER, connection=account.connection, choice=choice))


async def read(bench: Bench, account: SignedInAccount, path: str) -> tuple[int, bytes]:
    answer = await bench.ask(account, url=f"{FILES}/{path}")
    return answer.status, answer.body


async def search(bench: Bench, account: SignedInAccount, words: str) -> dict[str, Any]:
    url = str(httpx2.URL(FILES, params={"q": f"trashed = false and fullText contains '{words}'"}))
    return json.loads((await bench.ask(account, url=url)).body)


def contents_asked(bench: Bench) -> list[str]:
    """The requests that reached Google for what is in a file."""
    asked = [str(each.url) for each in bench.google.requests]
    return [each for each in asked if "alt=media" in each or "/export" in each]


async def test_what_is_under_a_picked_folder_is_read(bench: Bench, account: SignedInAccount) -> None:
    assert await read(bench, account, "cabin?alt=media") == (200, b"The cabin sleeps six")
    assert await read(bench, account, "plan/export?mimeType=text%2Fplain") == (200, b"We leave on Friday")
    said = json.loads((await read(bench, account, "cabin"))[1])
    assert (said["name"], said["madeByJess"]) == ("Cabin", False)
    # Where it is stays in the vault
    assert not {"parents", "appProperties"} & said.keys()


@pytest.mark.parametrize("path", READS)
async def test_a_file_outside_is_answered_as_one_that_does_not_exist(
    bench: Bench, account: SignedInAccount, path: str
) -> None:
    missing = await read(bench, account, f"nothing-there{path}")
    assert missing[0] == 404

    for outside in ("salary", "letter", "other"):
        assert await read(bench, account, f"{outside}{path}") == missing
    assert contents_asked(bench) == []


async def test_a_shortcut_or_a_moved_file_changes_nothing(bench: Bench, account: SignedInAccount) -> None:
    drive = drive_of(bench)
    drive.put("way-out", "Salary", kind=SHORTCUT, parents=("ski",), shortcutDetails={"targetId": "salary"})
    drive.put("way-in", "Cabin", kind=SHORTCUT, parents=("ski",), shortcutDetails={"targetId": "cabin"})
    for path in ("way-out", "way-out?alt=media", "salary?alt=media"):
        assert (await read(bench, account, path))[0] == 404
    assert (await read(bench, account, "way-in"))[0] == 200

    assert (await read(bench, account, "cabin?alt=media"))[0] == 200
    drive.files["cabins"]["parents"] = ["other"]
    bench.google.requests.clear()
    assert (await read(bench, account, "cabin?alt=media"))[0] == 404
    # A folder in itself, which Google doesn't make, ends too
    drive.files["other"]["parents"] = ["cabins"]
    assert (await read(bench, account, "cabin?alt=media"))[0] == 404
    assert contents_asked(bench) == []


async def count(bench: Bench, account: SignedInAccount, folder: str) -> tuple[int, dict[str, Any]]:
    answer = await bench.ask(account, url=f"{FILES}?within={folder}")
    return answer.status, json.loads(answer.body)


async def test_a_picked_folder_says_how_many_files_are_in_it_and_another_is_not_there(
    bench: Bench, account: SignedInAccount
) -> None:
    drive = drive_of(bench)
    drive.put("way-out", "Salary", kind=SHORTCUT, parents=("ski",), shortcutDetails={"targetId": "salary"})
    drive.put("thrown", "Old", parents=("cabins",), trashed=True)
    # In two folders, it is one file; a folder in itself, which Google doesn't make, ends too
    drive.files["plan"]["parents"] = ["ski", "cabins"]
    drive.files["ski"]["parents"] = ["cabins"]
    assert await count(bench, account, "ski") == (200, {"files": 2, "more": False})
    assert await count(bench, account, "house") == (200, {"files": 0, "more": False})

    missing = await count(bench, account, "nothing-there")
    assert missing[0] == 404
    # A file is no folder, also when Jess may read it
    for refused in ("other", "cabin", "way-out"):
        assert await count(bench, account, refused) == missing

    for number in range(20):
        drive.put(f"photo-{number}", f"Photo {number}", parents=("house",))
    status, said = await count(bench, account, "house")
    assert (status, said["more"]) == (200, True)
    assert 0 < said["files"] < 20


async def test_a_removed_account_leaves_no_choice_in_the_vault(bench: Bench, account: SignedInAccount) -> None:
    choices = DriveChoices(bench.vault.path)
    assert choices.of(USER, account.connection) == PICKED
    bench.sign_ins.forget(USER, account.connection)
    assert choices.of(USER, account.connection) == DriveChoice()


async def test_a_search_leaves_the_rest_out_without_a_word(bench: Bench, account: SignedInAccount) -> None:
    drive = drive_of(bench)
    for number in range(5):
        drive.put(f"far-{number}", f"Cabin {number}", parents=("other",))
    drive.put("way-out", "Cabin of someone", kind=SHORTCUT, parents=("ski",), shortcutDetails={"targetId": "far-1"})
    drive.put("late", "Cabin rules", parents=("house",))
    drive.put("thrown", "Cabin, old", parents=("house",), trashed=True)

    found = await search(bench, account, "cabin")

    assert found.keys() == {"files"}
    assert [each["id"] for each in found["files"]] == ["cabins", "cabin", "late"]
    assert await search(bench, account, "salary") == {"files": []}


async def test_with_the_notes_of_meetings_only_what_an_event_has_attached_is_read(
    bench: Bench, account: SignedInAccount
) -> None:
    await choose(bench, account, DriveChoice(sees=DriveSees.MEET))
    google = bench.google.accounts["1001"]
    google.drive.put("notes", "Notes of Kick-off", kind=DOCUMENT, content=b"Marta sends the offer", parents=("other",))
    main, attached = google.address, {"attachments": [{"fileId": "notes", "title": "Notes"}]}
    google.put_event(main, "kickoff", attached)
    google.put_event(main, "lunch", {})
    google.put_event(main, "off", attached | {"status": "cancelled"})
    (not_yours,) = [each["id"] for each in google.calendars.all() if each["accessRole"] == "reader"][:1]
    google.put_event(not_yours, "kickoff", attached)

    async def text_of(file: str, event: str, calendar: str = "primary") -> tuple[int, bytes]:
        query = httpx2.QueryParams({"mimeType": "text/plain", "calendar": calendar, "event": event})
        return await read(bench, account, f"{file}/export?{query}")

    assert await text_of("notes", "kickoff") == (200, b"Marta sends the offer")
    bench.google.requests.clear()
    # Its neighbor, another event, one called off, a calendar that isn't yours, and no event at all
    refused = [
        await text_of("letter", "kickoff"),
        await text_of("notes", "lunch"),
        await text_of("notes", "off"),
        await text_of("notes", "kickoff", not_yours),
        await read(bench, account, "notes/export?mimeType=text%2Fplain"),
        # Nor are folders you picked before
        await read(bench, account, "cabin?alt=media"),
    ]
    assert {status for status, _ in refused} == {404}
    assert contents_asked(bench) == []


@pytest.mark.parametrize("status", [403, 429, 503])
async def test_a_folder_google_does_not_answer_for_is_not_one_outside(
    bench: Bench, account: SignedInAccount, status: int
) -> None:
    drive = drive_of(bench)
    drive.put("late", "Cabin rules", parents=("house",))
    drive.failing["cabins"] = status

    # Neither "not there", nor the part of the search that could be checked
    assert (await read(bench, account, "cabin?alt=media"))[0] == status
    assert await bench.send(account, url=f"{FILES}?q=fullText+contains+'cabin'") == status
    assert contents_asked(bench) == []


async def test_a_calendar_that_does_not_answer_is_not_an_event_without_the_file(
    bench: Bench, account: SignedInAccount
) -> None:
    await choose(bench, account, DriveChoice(sees=DriveSees.MEET))
    google = bench.google.accounts["1001"]
    google.put_event(google.address, "kickoff", {"attachments": [{"fileId": "letter"}]})
    bench.google.unreachable.add("primary")

    assert (await read(bench, account, "letter?calendar=primary&event=kickoff"))[0] == 503


async def test_until_you_choose_only_what_jess_made_is_there(bench: Bench) -> None:
    account = await bench.signed_in("1001")
    drive = drive_of(bench)
    drive.put("made", "Offer", content=b"Mine", appProperties={"jess": str(USER)})
    drive.put("another", "Offer", content=b"Of another Jess", appProperties={"jess": str(uuid7())})
    drive.put("yours", "Offer", content=b"Yours")

    assert await read(bench, account, "made?alt=media") == (200, b"Mine")
    assert [each["id"] for each in (await search(bench, account, "offer"))["files"]] == ["made"]
    assert [(await read(bench, account, each))[0] for each in ("another", "yours")] == [404, 404]


async def test_choosing_less_holds_from_the_next_request(bench: Bench, account: SignedInAccount) -> None:
    assert (await read(bench, account, "cabin?alt=media"))[0] == 200

    await choose(bench, account, DriveChoice(sees=DriveSees.FOLDERS, folders=("house",)))
    assert (await read(bench, account, "cabin?alt=media"))[0] == 404
    await choose(bench, account, DriveChoice(sees=DriveSees.ALL))
    assert (await read(bench, account, "salary?alt=media"))[0] == 200
    await choose(bench, account, DriveChoice())
    assert (await read(bench, account, "salary?alt=media"))[0] == 404


@pytest.mark.parametrize(
    ("method", "url", "headers"),
    [
        ("GET", "https://www.googleapis.com/drive/v3/changes?pageToken=1", {}),
        ("GET", "https://www.googleapis.com/drive/v3/drives", {}),
        ("GET", f"{FILES}/cabin/permissions", {}),
        ("GET", f"{FILES}/cabin/revisions?fields=*", {}),
        ("DELETE", f"{FILES}/cabin/revisions/rev1", {}),
        ("PATCH", f"{FILES}/cabin/revisions/rev1", {}),
        ("POST", f"{FILES}/cabin/comments", {}),
        ("POST", f"{FILES}/cabin/comments/c1/replies", {}),
        ("POST", f"{FILES}/project", {}),
        ("GET", f"{FILES}/cabin?fields=*", {}),
        ("GET", f"{FILES}/cabin?alt=media&acknowledgeAbuse=true", {}),
        ("GET", f"{FILES}/plan/export?mimeType=application%2Fpdf", {}),
        ("GET", f"{FILES}?q=cabin&pageToken=page-2", {}),
        ("GET", f"{FILES}?q=cabin&q=salary", {}),
        ("GET", f"{FILES}/ski%2F..%2Fsalary", {}),
        ("GET", f"{FILES}/cabin", {"X-HTTP-Method-Override": "DELETE"}),
        ("DELETE", f"{FILES}/cabin", {}),
        ("DELETE", f"{FILES}/trash", {}),
        ("PATCH", f"{FILES}/cabin", {}),
        ("POST", f"{FILES}/cabin/copy", {}),
        ("POST", f"{FILES}/cabin/permissions", {}),
        ("POST", "https://www.googleapis.com/upload/drive/v3/files?uploadType=media", {}),
        ("POST", "https://www.googleapis.com/batch/drive/v3", {}),
    ],
)
async def test_nothing_else_is_sent_to_drive(
    bench: Bench, account: SignedInAccount, method: str, url: str, headers: dict[str, str]
) -> None:
    body = base64.b64encode(b"{}") if method in {"POST", "PATCH"} else b""
    with pytest.raises((RefusedAddressError, EffectNotAllowedError)):
        await bench.send(account, method=method, url=url, headers=headers, body=body)

    assert bench.google.requests == []


async def test_the_choice_of_one_account_is_not_anothers(bench: Bench, account: SignedInAccount) -> None:
    other = await bench.signed_in("2002")
    bench.google.accounts["2002"].drive.put("ski", "Ski", kind=FOLDER)

    assert (await read(bench, other, "ski"))[0] == 404
    # Nor another user's
    await bench.broker.keep_drive(
        KeepDrive(user=UUID(int=7), connection=account.connection, choice=DriveChoice(sees=DriveSees.ALL))
    )
    assert (await read(bench, account, "salary"))[0] == 404


async def test_the_self_check_finds_every_rule_holding() -> None:
    assert set((await self_check()).values()) == {True}
