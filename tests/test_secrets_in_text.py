"""What a dump's text is taken for a secret (tech §4.8): what is named as one, and not the words around it."""

import pytest

from jess.parsing.keys import REMOVED, find_secrets, without_keys


@pytest.mark.parametrize(
    ("text", "clean"),
    [
        ("DB_PASSWORD=hunter22", f"DB_PASSWORD={REMOVED}"),
        ('{"client_secret": "a \\"b\\" c", "id": 1}', f'{{"client_secret": "{REMOVED}", "id": 1}}'),
        ("api-key: 'xx yy zz'  # mine", f"api-key: '{REMOVED}'  # mine"),
        ("Wifi password: Sunflower for guests", f"Wifi password: {REMOVED} for guests"),
        ("see https://ana:pw@host/x", f"see https://ana:{REMOVED}@host/x"),
        ("Authorization: Bearer abcdef0123456789xyz", f"Authorization: Bearer {REMOVED}"),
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
        "max_tokens=4096",
        "See https://example.com:8080/a@b",
        "id: 3f2504e0-4f89-11d3-9a0c-0305e82c3301",
    ],
)
def test_words_and_where_a_secret_is_kept_stay(text: str) -> None:
    assert find_secrets(text) == []
