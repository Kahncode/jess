"""
Settings, highest priority first: environment variables, `.env`, then the YAML file that `CONFIG_YAML_PATH` names.

A nested setting is overridden with `__`: `DATABASE__URL` sets `database.url`. `${NAME}` in the YAML is replaced by the
environment variable NAME, or by the content of the file at path NAME (a mounted secret for example).
Unknown keys and unresolved references stop the app at startup.
"""

import os
import re
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from dotenv import load_dotenv
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, SecretStr
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

from shared.core.app_environment import AppEnvironment

CONFIG_VAR = "CONFIG_YAML_PATH"

NonEmptyStr = Annotated[str, Field(min_length=1)]
NonEmptySecret = Annotated[SecretStr, Field(min_length=1)]
LogLevel = Annotated[
    Literal["debug", "info", "warning", "error", "critical"],
    BeforeValidator(lambda v: v.lower() if isinstance(v, str) else v),
]


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DatabaseSettings(Section):
    """
    PostgreSQL, reached through psycopg. URLs are `postgresql://user:password@host:port/database`.

    `url` is the app's account, which owns no tables: only the API and the worker read it, so the migrations run
    without it. `owner_url` is the account that owns the schema: only the migrations read it, so the API and the worker
    run without it.
    """

    url: NonEmptySecret | None = None
    owner_url: NonEmptySecret | None = None
    # Above the worker's jobs at once, as one that writes in a calendar takes a second connection
    pool_size: int = Field(default=15, ge=1)

    def app_url(self) -> SecretStr:
        """The app account's URL, which the API and the worker can't start without."""
        if self.url is None:
            msg = "The API and the worker run as the app account: set database.url (DATABASE__URL)"
            raise RuntimeError(msg)
        return self.url


class Settings(BaseSettings):
    """Settings every app needs. An app adds its own in a subclass, see `jess.settings`."""

    # hide_input_in_errors: the rejected value can be a secret, and the error ends up in the logs
    model_config = SettingsConfigDict(env_nested_delimiter="__", frozen=True, hide_input_in_errors=True)

    app_name: str
    app_version: str
    # The commit the app was built from. The image sets both from its build (APP_VERSION, APP_COMMIT)
    app_commit: str = "unknown"
    app_environment: AppEnvironment = AppEnvironment.PRODUCTION  # Default to production for safety
    allowed_hosts: list[str] = []
    redirect_https: bool = False
    log_level: LogLevel = "info"

    @classmethod
    def load(cls) -> Self:
        load_dotenv()
        return cls()  # pyright: ignore[reportCallIssue] - the sources give the values

    def is_dev_environment(self) -> bool:
        return self.app_environment in (AppEnvironment.LOCAL, AppEnvironment.DEVELOPMENT)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,  # noqa: ARG003 - `load` puts .env in the environment
        file_secret_settings: PydanticBaseSettingsSource,  # noqa: ARG003
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return init_settings, env_settings, _ExpandingYamlSource(settings_cls, yaml_file=_config_path())


def _config_path() -> Path:
    path = os.getenv(CONFIG_VAR)
    if not path or not Path(path).is_file():
        msg = f"{CONFIG_VAR} must be the path of the YAML config file, got {path!r}"
        raise RuntimeError(msg)
    return Path(path)


def expand_references(value: Any) -> Any:  # noqa: ANN401
    """Replace each `${NAME}` in the strings of a parsed YAML document."""
    if isinstance(value, dict):
        return {key: expand_references(item) for key, item in value.items()}
    if isinstance(value, list):
        return [expand_references(item) for item in value]
    if isinstance(value, str):
        return re.sub(r"\$\{([^}]+)\}", _resolve_reference, value)
    return value


def _resolve_reference(match: re.Match[str]) -> str:
    name = match.group(1)
    if env_value := os.getenv(name):
        return env_value
    if Path(name).is_file():
        return Path(name).read_text(encoding="utf-8").strip()
    msg = f"{match.group(0)} in the config is neither an environment variable nor a file"
    raise ValueError(msg)


class _ExpandingYamlSource(YamlConfigSettingsSource):
    def _read_file(self, file_path: Path | Traversable) -> dict[str, Any]:
        return expand_references(super()._read_file(file_path))
