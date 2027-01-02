"""
What the broker of `secrets` lets Jess do with a project's files in Drive without asking (tech §4.9, §5.1, D221).

Only in a project's folder, where nobody else sees it, and so that no version is lost.
"""

import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest

from jess_secrets.crypto import new_key
from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.vault import Vault
from shared.drive_contract import DriveAction, DriveChoice, DriveSees, FileChange, KeepDrive, digest_of_text
from shared.drive_project_contract import OTHERS_SEE, VERSIONS_FULL, KeepFile
from shared.effect_contract import Level, TrustRule, TrustRules
from shared.sign_in_contract import SignedInAccount
from tests.fake_google.drive_api import FOLDER
from tests.google_bench import USER, Bench
from tests.test_google_drive_changes import FILES, claim, drive_of, said_yes, send, writes

PICKED = DriveChoice(sees=DriveSees.FOLDERS, write=True, folders=("ski",))
MINE = {"jess": str(USER)}


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(Vault.open(tmp_path / "vault.db", new_key()), drive=PICKED)


@pytest.fixture
async def account(bench: Bench) -> SignedInAccount:
    """A project of Jess's own folder, "made", and one of yours, "work", in "ski", which you let it write in."""
    account = await bench.signed_in("1001")
    await bench.broker.keep_drive(
        KeepDrive(user=USER, connection=account.connection, choice=PICKED, projects=("work",))
    )
    drive = drive_of(bench)
    for folder, parent in (("ski", "root"), ("work", "ski"), ("other", "root")):
        drive.put(folder, folder.title(), kind=FOLDER, parents=(parent,))
    drive.put("made", "Hull", kind=FOLDER, appProperties=MINE)
    drive.put("plan", "plan.md", content=b"Sand it", parents=("made",), appProperties=MINE)
    drive.put("yours", "yours.md", content=b"Yours", parents=("made",))
    drive.put("offer", "offer.md", content=b"An offer", parents=("work",))
    drive.put("beside", "beside.md", content=b"Beside", parents=("ski",))
    drive.put("letter", "letter.md", content=b"Private", parents=("other",))
    bench.google.requests.clear()
    return account


async def keep(bench: Bench, account: SignedInAccount, *, in_run: bool = False, **what: Any) -> int:  # noqa: ANN401
    body = base64.b64encode(KeepFile.model_validate(what).model_dump_json(exclude_none=True).encode())
    lease = {"run": uuid7(), "token": 1, "expires_at": datetime.now(UTC) + timedelta(minutes=5)}
    return await bench.send(account, method="POST", url=f"{FILES}/project", body=body, run=lease if in_run else None)


def _save(file: str, was: str = "rev1", content: bytes = b"New") -> dict[str, Any]:
    return {"action": "save", "file": file, "was": was, "content": base64.b64encode(content)}


async def test_a_save_in_a_projects_folder_keeps_the_version_before_for_good(
    bench: Bench, account: SignedInAccount
) -> None:
    drive = drive_of(bench)
    for file in ("plan", "yours", "offer"):
        assert await keep(bench, account, in_run=True, **_save(file)) == 200
        drive.revisions[file].drop_old()
        assert [drive.revisions[file].contents[each["id"]] for each in drive.revisions[file].all][1:] == [b"New"]
    # It is of a version that isn't the last any more
    bench.google.requests.clear()
    assert await keep(bench, account, **_save("plan", content=b"Mine")) == 412
    assert writes(bench) == []


@pytest.mark.parametrize(
    "what",
    [
        _save("beside"),
        _save("letter"),
        _save("made"),
        {"action": "add", "folder": "other", "name": "a", "content": ""},
        {"action": "add", "folder": "ski", "name": "a", "content": ""},
        {"action": "add", "folder": "plan", "name": "a", "content": ""},
        {"action": "folder", "folder": "other", "name": "a"},
        {"action": "rename", "file": "plan", "was": "rev1", "name": "a", "folder": "ski"},
        {"action": "rename", "file": "letter", "was": "rev1", "name": "a", "folder": "made"},
        {"action": "remove", "file": "beside", "was": "rev1"},
        {"action": "remove", "file": "work", "was": "rev1"},
        {"action": "put_back", "file": "plan"},
    ],
    ids=lambda each: f"{each['action']}-{each.get('file')}-{each.get('folder')}",
)
async def test_nothing_outside_a_projects_folder_is_written(
    bench: Bench, account: SignedInAccount, what: dict[str, Any]
) -> None:
    with pytest.raises(RefusedAddressError):
        await keep(bench, account, **what)
    assert writes(bench) == []


async def test_a_folder_of_yours_is_closed_once_you_let_jess_write_there_no_more(
    bench: Bench, account: SignedInAccount
) -> None:
    less = KeepDrive(
        user=USER,
        connection=account.connection,
        choice=PICKED.model_copy(update={"write": False}),
        projects=("work",),
    )
    await bench.broker.keep_drive(less)
    with pytest.raises(RefusedAddressError):
        await keep(bench, account, **_save("offer"))
    assert await keep(bench, account, **_save("plan")) == 200


async def test_what_others_see_is_never_saved_without_your_yes(bench: Bench, account: SignedInAccount) -> None:
    drive_of(bench).files["plan"]["shared"] = True
    assert await keep(bench, account, **_save("plan")) == OTHERS_SEE
    drive_of(bench).files["made"]["shared"] = True
    new: dict[str, Any] = {"action": "add", "folder": "made", "name": "a", "content": ""}
    assert await keep(bench, account, **new) == OTHERS_SEE
    assert writes(bench) == []


async def test_a_run_puts_no_file_you_made_in_the_trash(bench: Bench, account: SignedInAccount) -> None:
    yours: dict[str, Any] = {"action": "remove", "file": "yours", "was": "rev1"}
    with pytest.raises(RefusedAddressError):
        await keep(bench, account, in_run=True, **yours)
    assert writes(bench) == []
    assert await keep(bench, account, **yours) == 200
    assert drive_of(bench).files["yours"]["trashed"]


async def test_a_save_that_google_could_not_keep_for_good_is_refused(bench: Bench, account: SignedInAccount) -> None:
    for number in range(200):
        drive_of(bench).write("plan", str(number).encode(), kept=True)
    assert await keep(bench, account, **_save("plan", "rev201")) == VERSIONS_FULL
    assert writes(bench) == []


async def _get(bench: Bench, account: SignedInAccount, path: str) -> tuple[int, dict[str, Any]]:
    answer = await bench.ask(account, url=f"{FILES}{path}")
    return answer.status, json.loads(answer.body)


async def test_a_folders_files_come_whole_or_not_at_all(bench: Bench, account: SignedInAccount) -> None:
    drive = drive_of(bench)
    drive.put("deep", "Deep", kind=FOLDER, parents=("made",))
    for number in range(5):
        drive.put(f"photo-{number}", f"{number}.png", parents=("deep",))
    drive.put("thrown", "old.md", parents=("made",), trashed=True)

    _, said = await _get(bench, account, "?inside=made")
    within = {each["id"]: each["within"] for each in said["files"]}
    assert within == {"plan": [], "yours": [], "deep": []} | {f"photo-{each}": ["Deep"] for each in range(5)}
    assert not any("parents" in each or "appProperties" in each for each in said["files"])

    missing = await _get(bench, account, "?inside=nothing-there")
    assert missing[0] == 404
    for path in ("?inside=other", "/letter/revisions", "/letter/revisions/rev1", "/letter/comments"):
        assert await _get(bench, account, path) == missing
    assert (await bench.ask(account, url=f"{FILES}/beside/revisions/rev1")).body == b"Beside"


async def test_an_answer_to_a_comment_is_the_very_one_allowed(bench: Bench, account: SignedInAccount) -> None:
    drive = drive_of(bench)
    thread = drive.comment("plan", "Which paint?")
    drive.files["plan"]["shared"] = True
    words = "Use the blue one"
    answer = FileChange(action=DriveAction.ANSWER, file="plan", comment=thread["id"], text=digest_of_text(words))
    effect = claim(bench, answer, version=thread["modifiedTime"], reaches_others=True)
    rule = TrustRule(connection=account.connection, action=DriveAction.ANSWER, space=USER, level=Level.SILENT)
    await bench.broker.keep_rules(TrustRules(user=USER, rules=[rule]))

    # Others read it, so no rule is enough, and `jess` can't say that they don't
    with pytest.raises(EffectNotAllowedError):
        await send(bench, account, answer, effect, words)
    with pytest.raises(RefusedAddressError):
        await send(bench, account, answer, effect.model_copy(update={"reaches_others": False}), words)
    with pytest.raises(RefusedAddressError):
        await send(bench, account, answer, await said_yes(bench, account, effect), "Something else")
    assert thread["replies"] == []

    assert await send(bench, account, answer, await said_yes(bench, account, effect), words) == 200
    assert [each["content"] for each in thread["replies"]] == [words]
    # The thread went on since
    assert await send(bench, account, answer, await said_yes(bench, account, effect), words) == 412
