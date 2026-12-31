import pytest

from library.scripts.export_prompt import Given, run


@pytest.mark.parametrize(
    "asked",
    [
        "one zip file",
        "Tasks",
        "runs by itself",
        "skills",
        "Scripts",
        "remember",
        "Notes",
        "rules",
        "settings",
        "README",
    ],
)
def test_it_asks_for_everything(asked: str) -> None:
    assert asked in run(Given()).message


def test_it_asks_for_no_secret_and_changes_nothing() -> None:
    message = run(Given()).message
    assert "no password, key, token" in message
    assert "Change and delete nothing here" in message


def test_the_readme_is_in_the_language_given() -> None:
    assert "README.md, in French:" in run(Given(language=" French ")).message
