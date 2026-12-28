"""The keys and passwords in a dump (tech §4.8): you are told where each was, and nothing else holds one."""

import json
import logging
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.settings import JessSettings
from tests.import_desk import Importing, import_desk, zipped

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")

# Invented, and each in its service's own form or named as one
GITHUB = "ghp_" + "x7Kq" * 9
PASSWORD = "corr3ct-horse"  # noqa: S105 - invented
OPENROUTER = "sk-or-v1-" + "ab12" * 8
# Of no known form, in a column that could be of ids
NO_FORM = "9f8e7d6c5b4a39281706f5e4d3c2b1a0"
SECRETS = (GITHUB, PASSWORD, OPENROUTER, NO_FORM)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Importing]:
    async with import_desk(settings, database, user_id, tmp_path, monkeypatch) as importing:
        yield importing


async def test_a_key_in_a_dump_is_in_no_table_no_log_and_nothing_a_model_is_given(
    desk: Importing, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    email = f"From: a@b.example\nTo: c@d.example\nSubject: The key\nDate: Mon, 7 Dec 2026 10:00:00 +0000\n\n{GITHUB}\n"
    import_id = await desk.add(
        {
            "dump.zip": zipped(
                {
                    "notes.md": f"Deploy with {GITHUB}.\nThen rest.",
                    ".env": f"# The database\nDB_PASSWORD={PASSWORD}\nexport OPENROUTER='{OPENROUTER}'\n",
                    "accounts.csv": f"id,site,password\n1,bank.example,{PASSWORD}\n",
                    "services.csv": f"service,key\nbank,{NO_FORM}\n",
                    "jobs.json": json.dumps({"jobs": [{"id": "a", "run": f"curl -H 'Bearer {OPENROUTER}'"}]}),
                    "config.yaml": f"url: postgres://jess:{PASSWORD}@db/jess\n",
                    "mail.eml": email,
                    f"{GITHUB}.md": "Named so",
                }
            )
        },
        source=f"My {GITHUB}",
    )
    pieces = await desk.pieces(import_id)
    texts = {
        at: (await desk.get(import_id, f"/pieces/{each['id']}"))["text"]
        for at, each in pieces.items()
        if not each["left_out"]
    }
    assert texts["notes.md"] == "Deploy with [key removed].\nThen rest."
    assert json.loads(texts["accounts.csv:1"]) == {"id": "1", "site": "bank.example", "password": "[key removed]"}
    assert texts["config.yaml"] == "url: postgres://jess:[key removed]@db/jess\n"

    # One that holds nothing else is left out, and its text is refused
    assert {at for at, each in pieces.items() if each["left_out"]} == {".env"}
    for what in ("", "/file"):
        refused = await desk.desk.api.get(f"/api/imports/{import_id}/pieces/{pieces['.env']['id']}{what}")
        assert (refused.status_code, refused.json()["error"]) == (409, "only_secrets")
    # Nor is a file with one given whole
    whole = await desk.desk.api.get(f"/api/imports/{import_id}/pieces/{pieces['notes.md']['id']}/file")
    assert (whole.status_code, whole.json()["error"]) == (409, "text_only")

    # You see where each was
    places = await desk.get(import_id, "/secrets")
    assert {(each["path"], each["row"], each["name"], each["place"]) for each in places} == {
        ("notes.md", None, "GitHub", "line 1"),
        (".env", None, "Password", "line 2"),
        (".env", None, "OpenRouter", "line 3"),
        ("accounts.csv", 1, "Password", "password"),
        ("services.csv", 1, "Password", "key"),
        ("jobs.json", 1, "OpenRouter", "run"),
        ("config.yaml", None, "Password", "line 1"),
        ("mail.eml", None, "GitHub", "line 6"),
    }

    readable = "SELECT relname FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace"
    readable += " AND has_table_privilege(oid, 'SELECT')"
    tables = (await desk.desk.run(readable)).scalars().all()
    assert {"import_pieces", "import_files", "idempotency_keys", "procrastinate_jobs"} <= set(tables)
    # As text, the stored answers too, which are bytes
    stored = "SELECT coalesce(string_agg(to_jsonb(each)::text, ' '), '') FROM {} each"
    rows = [(await desk.desk.run(stored.format(name))).scalar_one() for name in tables]
    answers = "SELECT coalesce(string_agg(convert_from(body, 'UTF8'), ' '), '') FROM idempotency_keys"
    rows.append((await desk.desk.run(answers)).scalar_one())
    out, errors = capfd.readouterr()
    said = json.dumps([texts, places, pieces, await desk.get(import_id)])
    for secret in SECRETS:
        assert all(secret not in each for each in (*rows, out, errors, caplog.text, said))


async def test_a_table_named_after_its_passwords_is_read_again_as_a_table(desk: Importing) -> None:
    table = f"id,site,password\n1,bank.example,{PASSWORD}\n"
    long = table + "".join(f"{n},shop.example,{PASSWORD}\n" for n in range(2, 50_003))
    # One file alone, whose name is stored before it is read, and one in an archive
    files = {"Passwords 2026.csv": table.encode(), "dump.zip": zipped({"Passwords 2025.csv": long})}
    import_id = await desk.add(files)
    pieces = await desk.pieces(import_id)
    assert set(pieces) == {"Passwords 2026.csv:1", "Passwords 2025.csv"}
    row, whole = [
        (await desk.get(import_id, f"/pieces/{pieces[at]['id']}"))["text"]
        for at in ("Passwords 2026.csv:1", "Passwords 2025.csv")
    ]
    assert json.loads(row) == {"id": "1", "site": "bank.example", "password": "[key removed]"}
    assert "50002,shop.example,[key removed]" in whole
    assert PASSWORD not in whole
