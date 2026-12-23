from pathlib import Path

import pytest
from pydantic import ValidationError

from jess.settings import JessSettings
from jess_backups.settings import BackupsSettings
from jess_secrets.settings import SecretsSettings

ROOT = Path(__file__).parents[1]
BASE = "app_name: test\napp_version: 1.0.0\n"
DATABASE = "database: {url: 'postgresql://h/db'}\n"


class Config:
    """Writes the YAML file that the settings load."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self, text: str) -> JessSettings:
        self.path.write_text(BASE + text, encoding="utf-8")
        return JessSettings.load()


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    path = tmp_path / "config dir é" / "config.yaml"
    path.parent.mkdir()
    monkeypatch.setenv("CONFIG_YAML_PATH", str(path))
    return Config(path)


@pytest.mark.parametrize("path", sorted((ROOT / "jess" / "config").glob("*.yaml")), ids=lambda path: path.name)
def test_every_config_file_loads(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONFIG_YAML_PATH", str(path))
    # The production configs read the passwords from the secret files Compose mounts: a reference resolves to the
    # environment variable of that name first, which stands in for the files here
    for secret in ("db_app_password", "db_owner_password"):
        monkeypatch.setenv(f"/run/secrets/{secret}", "password")
    assert path.name.startswith(f"config.{JessSettings.load().app_environment}.")


@pytest.mark.parametrize("path", sorted((ROOT / "jess_secrets" / "config").glob("*.yaml")), ids=lambda path: path.name)
def test_every_secrets_config_file_loads(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONFIG_YAML_PATH", str(path))
    assert path.name == f"config.{SecretsSettings.load().app_environment}.yaml"


def test_the_backups_config_file_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONFIG_YAML_PATH", str(ROOT / "jess_backups" / "config" / "config.prod.yaml"))
    BackupsSettings.load()


def test_environment_variables_win_over_the_file(config: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE__URL", "postgresql://from-env/db")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    settings = config.load("log_level: debug\ndatabase:\n  url: postgresql://from-file/db\n  pool_size: 3")
    assert settings.log_level == "warning"
    assert settings.database.app_url().get_secret_value() == "postgresql://from-env/db"
    assert settings.database.pool_size == 3


def test_references_are_replaced(config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mounted = tmp_path / "mounted secret é"
    mounted.write_text("postgresql://from-file/db\n", encoding="utf-8")
    monkeypatch.setenv("SOME_URL", "postgresql://from-env/db")
    settings = config.load(f"database: {{url: '${{SOME_URL}}', owner_url: '${{{mounted.as_posix()}}}'}}")
    assert settings.database.app_url().get_secret_value() == "postgresql://from-env/db"
    assert settings.database.owner_url
    assert settings.database.owner_url.get_secret_value() == "postgresql://from-file/db"


def test_unresolved_reference_is_an_error(config: Config) -> None:
    with pytest.raises(ValueError, match="NOT_SET_ANYWHERE"):
        config.load("database: {url: '${NOT_SET_ANYWHERE}'}")


@pytest.mark.parametrize(
    ("text", "error"),
    [
        (DATABASE + "log_levle: debug", "log_levle"),
        (DATABASE + "worker: {concurency: 2}", "concurency"),
        (DATABASE + "worker: {tick_interval_seconds: 60, stale_after_seconds: 30}", "stale_after_seconds"),
        ("database: {url: ''}", "url"),
        ("app_environment: prod", "database"),
    ],
)
def test_mistakes_are_errors(config: Config, text: str, error: str) -> None:
    with pytest.raises(ValidationError, match=error):
        config.load(text)


def test_missing_file_is_an_error(config: Config) -> None:
    assert not config.path.exists()
    with pytest.raises(RuntimeError, match="CONFIG_YAML_PATH"):
        JessSettings.load()


def test_secrets_are_not_in_the_representation(config: Config) -> None:
    hidden = "hidden"
    settings = config.load(
        f"database: {{url: 'postgresql://app:{hidden}@h/db', owner_url: 'postgresql://o:{hidden}@h/db'}}"
    )
    assert hidden not in repr(settings)


def test_rejected_value_is_not_in_the_error(config: Config) -> None:
    with pytest.raises(ValidationError, match="passwrod") as error:
        config.load("database: {url: 'postgresql://h/db', passwrod: hidden}")
    assert "hidden" not in str(error.value)
