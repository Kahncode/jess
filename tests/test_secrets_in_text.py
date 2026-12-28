"""What a dump's text is taken for a secret (tech §4.8): what is named as one, and not the words around it."""

import json
from io import BytesIO

import openpyxl
import pytest

from jess.parsing.keys import REMOVED, find_secrets, without_keys
from jess.parsing.model import Asked, Limits
from jess.parsing.sifting import sift


@pytest.mark.parametrize(
    ("text", "clean"),
    [
        ("DB_PASSWORD=hunter22", f"DB_PASSWORD={REMOVED}"),
        ('{"client_secret": "a \\"b\\" c", "id": 1}', f'{{"client_secret": "{REMOVED}", "id": 1}}'),
        ("api-key: 'xx yy zz'  # mine", f"api-key: '{REMOVED}'  # mine"),
        ("Wifi password: Sunflower for guests", f"Wifi password: {REMOVED} for guests"),
        ("see https://ana:pw@host/x", f"see https://ana:{REMOVED}@host/x"),
        ("Authorization: Bearer abcdef0123456789xyz", f"Authorization: Bearer {REMOVED}"),
        # A line of settings: all that follows, whatever is in it
        ("DB_PASSWORD=Xk9(mQ2!zR\nA=1", f"DB_PASSWORD={REMOVED}\nA=1"),
        ("DB_PASSWORD=Ab3[kkd99", f"DB_PASSWORD={REMOVED}"),
        ("export DB_PASSWORD=ab,cdef99xyz", f"export DB_PASSWORD={REMOVED}"),
        ("DB_PASSWORD=Tr0ub4dor;xyz'9rest", f"DB_PASSWORD={REMOVED}"),
        ("""DB_PASSWORD="ab"cd'e f'""", f"DB_PASSWORD={REMOVED}"),
        ("SMTP_PASS=hunter22x", f"SMTP_PASS={REMOVED}"),
        ("API_KEYS=abcdef12345", f"API_KEYS={REMOVED}"),
        ("PASSWORD=${DB_PASSWORD:-hunter22}", f"PASSWORD={REMOVED}"),
        ("  password: ab,cdef99xyz", f"  password: {REMOVED}"),
        ('password: "abcd"efg9', f"password: {REMOVED}"),
        ('run -e "DB_PASSWORD=Xk9(mQ2!zR" db', f'run -e "DB_PASSWORD={REMOVED}'),
        ('token = os.getenv("TOKEN", "hunter22")', f"token = {REMOVED}"),
        ('login(password=SecretStr("hunter22"))', f"login(password={REMOVED}"),
        # In notes, on a command's line and in XML
        ("**Password:** hunter22x", f"**Password:** {REMOVED}"),
        ("Password: `hunter22x`.", f"Password: {REMOVED}"),
        ("Password:\nhunter22x\nThen", f"Password:\n{REMOVED}\nThen"),
        ("passwords:\n  - hunter22x", f"passwords:\n  - {REMOVED}"),
        ("The password is hunter22x.", f"The password is {REMOVED}."),
        ("db --password hunter22x -v", f"db --password {REMOVED} -v"),
        ("<password>hunter22x</password>", f"<password>{REMOVED}</password>"),
        # One secret, though two rules find it
        ("token=ghp_" + "x7Kq" * 9, f"token={REMOVED}"),
    ],
)
def test_a_secret_is_taken_out_alone(text: str, clean: str) -> None:
    assert without_keys(text, find_secrets(text)) == clean


@pytest.mark.parametrize(
    "text",
    [
        "password: change it every month",
        "The token: every time you ask",
        "PASSWORD=${DB_PASSWORD}",
        "password: null",
        "token = os.environ['TOKEN']",
        "login(password=os.getenv('DB_PASSWORD'), user=me)",
        "max_tokens=4096",
        "The password is on page 2 of the notebook",
        "To reset your password https://example.com/help2",
        "PASSWORD=\nPORT2=hello22",
        "Password:\nUser: ana2027",
        "bypass=always",
        "See https://example.com:8080/a@b",
        "id: 3f2504e0-4f89-11d3-9a0c-0305e82c3301",
    ],
)
def test_words_and_where_a_secret_is_kept_stay(text: str) -> None:
    assert find_secrets(text) == []


def _workbook() -> bytes:
    book, made = openpyxl.Workbook(), BytesIO()
    assert book.active is not None
    for row in (["My logins"], ["site", "password"], ["bank"], ["shop", "hunter22x"]):
        book.active.append(row)
    book.save(made)
    return made.getvalue()


HEX = "9f8e7d6c5b4a39281706f5e4d3c2b1a0"
LONG = "id,password\n" + "".join(f"{n},hunter22x\n" for n in range(50_001))


@pytest.mark.parametrize(
    ("content", "asked", "secrets", "left"),
    [
        (_workbook(), Asked(), 1, f"shop\t{REMOVED}"),
        # Too long to go through its rows
        (LONG.encode(), Asked(is_csv=True), 1, f"\n50000,{REMOVED}\n"),
        (LONG.replace("\n", "\r").encode(), Asked(is_csv=True), 1, f"\n50000,{REMOVED}\n"),
        (b"| site | password |\n|---|---|\n| bank | hunter22x |\n", Asked(), 1, f"|---|---|\n| bank |{REMOVED}|"),
        (json.dumps({"note": "|a|token|\n|b|hunter22x|"}).encode(), Asked(), 1, f"|b|{REMOVED}|"),
        # Not a table
        (b'{"password": ["hunter22x"], "max_tokens": 4096}', Asked(), 1, '"max_tokens": 4096'),
        (json.dumps({"bank": {"key": HEX}, "b": "x"}).replace(HEX, HEX + "hunter22x").encode(), Asked(), 1, '"b": "x"'),
    ],
    ids=["sheet", "long table", "long table of an old Mac", "Markdown", "Markdown in JSON", "JSON", "a key in JSON"],
)
def test_what_is_named_a_secret_by_its_column_or_its_field_is_taken_out(
    content: bytes, asked: Asked, secrets: int, left: str
) -> None:
    [thing] = sift(content, asked, Limits()).things
    text = sift(content, asked.model_copy(update={"text": True}), Limits()).text
    assert text is not None
    assert "hunter22x" not in text
    assert left in text
    assert len(thing.secrets) == secrets


def test_a_column_key_is_an_id_only_when_it_is_plainly_one() -> None:
    table = f"service,key,password,password\nbank,{HEX},a1,hunter22x\nshop,{HEX[::-1]},b2,hunter22x\n".encode()
    things = sift(table, Asked(is_csv=True), Limits()).things
    assert [(each.external_id, len(each.secrets)) for each in things] == [(None, 3), (None, 3)]
    issues = sift(b"key,title\nHOME-1,Paint\nHOME-2,Call\n", Asked(is_csv=True), Limits()).things
    assert [each.external_id for each in issues] == ["HOME-1", "HOME-2"]
