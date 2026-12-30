"""
What the broker of `secrets` lets Jess change in Drive (tech §1.5, §5.1): the exact effect that something allows.

What others see, sharing and deleting go only with your yes to that change.
"""

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest

from jess_secrets.crypto import new_key
from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.vault import Vault
from shared.drive_contract import (
    ChangeRequest,
    DriveAction,
    DriveChoice,
    DriveSees,
    FileChange,
    FileKind,
    KeepDrive,
    ShareRole,
    digest_of_text,
)
from shared.effect_contract import Claim, Grant, Level, TrustRule, TrustRules
from shared.sign_in_contract import SignedInAccount
from tests.fake_google.drive_api import FOLDER, FakeDrive
from tests.google_bench import USER, Bench

FILES = "https://www.googleapis.com/drive/v3/files"
PICKED = DriveChoice(sees=DriveSees.FOLDERS, write=True, folders=("ski", "team"))
TEXT = "We leave on Saturday"
WRITTEN = digest_of_text(TEXT)
NEW = FileChange(action=DriveAction.CREATE, name="Plan B", kind=FileKind.TEXT, text=WRITTEN, folder="ski")
CHANGED = FileChange(action=DriveAction.CHANGE, file="plan", text=WRITTEN)
MOVED = FileChange(action=DriveAction.MOVE, file="plan", folder="cabins")
SHARED = FileChange(action=DriveAction.SHARE, file="plan", to="sam@example.org", role=ShareRole.READER)
DELETED = FileChange(action=DriveAction.DELETE, file="plan")


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(Vault.open(tmp_path / "vault.db", new_key()), drive=PICKED)


@pytest.fixture
async def account(bench: Bench) -> SignedInAccount:
    account = await bench.signed_in("1001")
    await choose(bench, account, PICKED)
    drive = drive_of(bench)
    drive.put("ski", "Ski", kind=FOLDER)
    drive.put("cabins", "Cabins", kind=FOLDER, parents=("ski",))
    drive.put("team", "Team", kind=FOLDER, shared=True)
    drive.put("other", "Other", kind=FOLDER)
    drive.put("plan", "Plan", content=b"We leave on Friday", parents=("ski",))
    drive.put("minutes", "Minutes", content=b"All agreed", parents=("team",), shared=True)
    drive.put("letter", "Letter", content=b"Private", parents=("other",))
    # An action of each kind goes without a card where a rule may let it
    rules = [
        TrustRule(connection=account.connection, action=each, space=USER, level=Level.SILENT) for each in DriveAction
    ]
    await bench.broker.keep_rules(TrustRules(user=USER, rules=rules))
    bench.google.requests.clear()
    return account


def drive_of(bench: Bench) -> FakeDrive:
    return bench.google.accounts["1001"].drive


async def choose(bench: Bench, account: SignedInAccount, choice: DriveChoice) -> None:
    await bench.broker.keep_drive(KeepDrive(user=USER, connection=account.connection, choice=choice))


def claim(bench: Bench, change: FileChange, **more: Any) -> Claim:  # noqa: ANN401
    """The effect as `jess` declares it when it is honest."""
    file = drive_of(bench).files.get(change.file or "")
    seen = any(drive_of(bench).files.get(each or "", {}).get("shared") for each in (change.file, change.folder))
    given = {
        "action": change.action,
        "space": USER,
        "target": change.target,
        "version": file["version"] if file else None,
        "digest": hashlib.sha256(change.model_dump_json().encode()).hexdigest(),
        "file": change,
        "recipients": (change.to,) if change.to else (),
        "reaches_others": seen or change.action is DriveAction.SHARE,
        "undoable": change.action not in {DriveAction.SHARE, DriveAction.DELETE},
        "tainted": False,
        "answers_you": False,
    }
    return Claim.model_validate(given | more)


async def said_yes(bench: Bench, account: SignedInAccount, effect: Claim) -> Claim:
    same = effect.model_dump(include={"action", "digest", "target", "version", "file"})
    expires_at = datetime.now(UTC) + timedelta(hours=1)
    grant = Grant(id=uuid7(), user=USER, connection=account.connection, expires_at=expires_at, **same)
    await bench.broker.keep_grant(grant)
    return effect.model_copy(update={"grant": grant.id})


async def send(
    bench: Bench, account: SignedInAccount, change: FileChange, effect: Claim | None, text: str | None = None
) -> int:
    asked = ChangeRequest(change=change, text=text if text is not None or change.text is None else TEXT)
    body = base64.b64encode(asked.model_dump_json().encode())
    return await bench.send(account, method="POST", url=FILES, body=body, effect=effect)


def writes(bench: Bench) -> list[str]:
    return [f"{each.method} {each.url.path}" for each in bench.google.requests if each.method != "GET"]


async def test_what_you_allowed_is_written(bench: Bench, account: SignedInAccount) -> None:
    drive = drive_of(bench)
    assert await send(bench, account, NEW, claim(bench, NEW)) == 200
    (made,) = [each for each in drive.files.values() if each["name"] == "Plan B"]
    assert (made["parents"], drive.contents[made["id"]].decode().strip()) == (["ski"], TEXT)
    # The mark of what Jess made is this one's
    assert made["appProperties"] == {"jess": str(USER)}

    assert await send(bench, account, CHANGED, claim(bench, CHANGED)) == 200
    assert drive.contents["plan"].decode().strip() == TEXT
    assert await send(bench, account, MOVED, claim(bench, MOVED)) == 200
    assert drive.files["plan"]["parents"] == ["cabins"]

    assert await send(bench, account, SHARED, await said_yes(bench, account, claim(bench, SHARED))) == 200
    (share,) = drive.shares
    assert (share["type"], share["role"], share["emailAddress"]) == ("user", "reader", "sam@example.org")
    # Shared now, so its deletion reaches others: to the trash, never for good
    assert await send(bench, account, DELETED, await said_yes(bench, account, claim(bench, DELETED))) == 200
    assert drive.files["plan"]["trashed"]


@pytest.mark.parametrize("change", [SHARED, DELETED], ids=["sharing", "deleting"])
async def test_sharing_and_deleting_ask_each_time_whatever_a_rule_says(
    bench: Bench, account: SignedInAccount, change: FileChange
) -> None:
    for answers_you in (False, True):
        with pytest.raises(EffectNotAllowedError):
            await send(bench, account, change, claim(bench, change, answers_you=answers_you))

    # A yes is for once
    allowed = await said_yes(bench, account, claim(bench, change))
    assert await send(bench, account, change, allowed) == 200
    with pytest.raises(EffectNotAllowedError):
        await send(bench, account, change, allowed)


@pytest.mark.parametrize(
    "change",
    [
        NEW.model_copy(update={"folder": "team"}),
        CHANGED.model_copy(update={"file": "minutes"}),
        MOVED.model_copy(update={"folder": "team"}),
    ],
    ids=["a new file", "a change", "a move"],
)
async def test_what_others_see_needs_your_yes(bench: Bench, account: SignedInAccount, change: FileChange) -> None:
    with pytest.raises(EffectNotAllowedError):
        await send(bench, account, change, claim(bench, change))
    # Nor may `jess` say that nobody sees it
    with pytest.raises(RefusedAddressError):
        await send(bench, account, change, claim(bench, change, reaches_others=False))
    assert writes(bench) == []

    assert await send(bench, account, change, await said_yes(bench, account, claim(bench, change))) == 200


@pytest.mark.parametrize(
    "change",
    [
        NEW.model_copy(update={"folder": "other"}),
        NEW.model_copy(update={"folder": "nothing-there"}),
        NEW.model_copy(update={"folder": "plan"}),
        MOVED.model_copy(update={"folder": "other"}),
        MOVED.model_copy(update={"file": "letter"}),
        MOVED.model_copy(update={"file": "cabins", "folder": "ski"}),
        CHANGED.model_copy(update={"file": "letter"}),
        SHARED.model_copy(update={"file": "letter"}),
        SHARED.model_copy(update={"file": "ski"}),
        DELETED.model_copy(update={"file": "letter"}),
        DELETED.model_copy(update={"file": "ski"}),
    ],
    ids=lambda each: f"{each.action}-{each.file}-{each.folder}",
)
async def test_a_file_or_folder_outside_is_never_changed_even_with_a_yes(
    bench: Bench, account: SignedInAccount, change: FileChange
) -> None:
    with pytest.raises(RefusedAddressError):
        await send(bench, account, change, await said_yes(bench, account, claim(bench, change)))
    assert writes(bench) == []


async def test_a_yes_lets_out_that_change_alone(bench: Bench, account: SignedInAccount) -> None:
    async def refused(change: FileChange, effect: Claim | None, text: str | None = None) -> bool:
        try:
            await send(bench, account, change, effect, text)
        except EffectNotAllowedError, RefusedAddressError:
            return True
        return False

    async def yes(change: FileChange) -> Claim:
        return await said_yes(bench, account, claim(bench, change))

    assert await refused(CHANGED, None)
    assert await refused(CHANGED, await yes(CHANGED), text="We leave today")
    assert await refused(DELETED, await yes(CHANGED))
    assert await refused(CHANGED.model_copy(update={"file": "minutes"}), await yes(CHANGED))
    assert await refused(SHARED.model_copy(update={"to": "eve@example.org"}), await yes(SHARED))
    assert await refused(SHARED.model_copy(update={"role": ShareRole.WRITER}), await yes(SHARED))
    assert await refused(SHARED, (await yes(SHARED)).model_copy(update={"recipients": ()}))
    assert writes(bench) == []


async def test_a_file_changed_since_is_left_as_it_is(bench: Bench, account: SignedInAccount) -> None:
    allowed = await said_yes(bench, account, claim(bench, CHANGED))
    drive_of(bench).touch("plan")

    assert await send(bench, account, CHANGED, allowed) == 412
    assert writes(bench) == []


async def test_nothing_changes_when_google_does_not_say_where_the_file_goes(
    bench: Bench, account: SignedInAccount
) -> None:
    drive_of(bench).failing["ski"] = 503
    drive_of(bench).put("deep", "Deep", kind=FOLDER, parents=("cabins",))
    change = NEW.model_copy(update={"folder": "deep"})
    await choose(bench, account, PICKED.model_copy(update={"folders": ("team",)}))

    assert await send(bench, account, change, claim(bench, change)) == 503
    assert writes(bench) == []


async def test_without_filing_only_what_jess_made_changes(bench: Bench, account: SignedInAccount) -> None:
    await choose(bench, account, PICKED.model_copy(update={"write": False}))
    for change in (CHANGED, NEW, MOVED):
        with pytest.raises(RefusedAddressError):
            await send(bench, account, change, claim(bench, change))

    drive_of(bench).put("made", "Offer", content=b"Mine", appProperties={"jess": str(USER)})
    for change in (CHANGED.model_copy(update={"file": "made"}), NEW.model_copy(update={"folder": None})):
        assert await send(bench, account, change, claim(bench, change)) == 200


async def test_jess_never_writes_its_own_mark_or_a_field_beside(bench: Bench, account: SignedInAccount) -> None:
    asked = ChangeRequest(change=NEW, text=TEXT).model_dump(mode="json")
    marked = asked | {"change": asked["change"] | {"appProperties": {"jess": str(USER)}}}
    for body in (marked, asked | {"appProperties": {"jess": str(USER)}}):
        given = base64.b64encode(str(body).replace("'", '"').replace("None", "null").encode())
        with pytest.raises(RefusedAddressError):
            await bench.send(account, method="POST", url=FILES, body=given, effect=claim(bench, NEW))
    assert writes(bench) == []
