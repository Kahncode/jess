"""The user's settings (tech §2.6), as M1 uses them, read with their defaults and changed by one command."""

import re
import uuid
import zoneinfo
from enum import StrEnum
from functools import cache
from typing import Annotated, Any, Self

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, StringConstraints, field_validator
from sqlalchemy import delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, Done, execute
from jess.db.models import Place, Shortcut, UserSettings
from jess.db.user import require_user


class UpdateMode(StrEnum):
    """Whether a new release installs by itself, or after a yes on its card (tech §1.10)."""

    AUTO = "auto"
    ASK = "ask"


class WebSearch(StrEnum):
    """What searches the web (tech §5.4): Jess itself, for free, the model provider, paid with your key there, or tools you picked."""

    JESS = "jess"
    PROVIDER = "provider"
    # Those of `mcp_tools` that say so (`jess.commands.mcp.searching`)
    CONNECTION = "connection"


class Upkeep(StrEnum):
    """How often Jess keeps your scripts and skills in order (tech §4.6)."""

    WEEKLY = "weekly"
    MONTHLY = "monthly"
    OFF = "off"


@cache
def _time_zones() -> frozenset[str]:
    return frozenset(zoneinfo.available_timezones())


def _known_time_zone(value: str) -> str:
    if value not in _time_zones():
        msg = f"Unknown time zone: {value}"
        raise ValueError(msg)
    return value


def _without_controls(value: object) -> object:
    """A pasted tab or line break becomes a space: a place's address, which home is too, takes no control character."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", value) if isinstance(value, str) else value


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
HomePlace = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    # Last, so it runs first
    BeforeValidator(_without_controls),
]
TimeZone = Annotated[str, AfterValidator(_known_time_zone)]
# A BCP 47 language tag, as the browser reports it (`navigator.language`)
Locale = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*$", max_length=35)]
Region = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
Action = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.-]{0,63}$")]
Key = Annotated[str, StringConstraints(min_length=1, max_length=32)]
BackupLimit = Annotated[int, Field(ge=1, le=1_000_000)]
PlanningWeeks = Annotated[int, Field(ge=1, le=4)]
SlowBurnNumber = Annotated[int, Field(ge=1, le=7)]
NotifyLimit = Annotated[int, Field(ge=1, le=100)]
DEFAULT_BACKUP_LIMIT_GB = 5

LABELS = {
    "name": "name",
    "home_place": "home place",
    "home_time_zone": "home time zone",
    "locale": "locale",
    "region_override": "region for formats",
    "theme_enabled": "theme",
    "update_mode": "updates",
    "shortcuts": "shortcuts",
    "keys_shown": "keys on buttons",
    "backup_limit_gb": "limit for your backups' size",
    "planning_weeks": "weeks planned at once",
    "slow_burn_a_week": "things you never get to, a week",
    "slow_burn_under_way": "things you never get to, under way at once",
    "notify_decisions": "notifications of decisions that can't wait",
    "notify_failures": "notifications of failures",
    "notify_asked": "notifications you asked for",
    "notify_check_ins": "notifications of your check-ins",
    "notify_together": "notifications of tasks we do together",
    "notify_limit": "most notifications a day",
    "web_search": "web search",
    "upkeep": "keeping your scripts and skills in order",
    "looks_back": "learning from my own work",
}


class SettingsView(BaseModel):
    """Every setting, with its default while the user never changed it. Off and asking are the safe positions."""

    name: str | None = None
    home_place: str | None = None
    home_time_zone: str | None = None
    locale: str | None = None
    # The device's time zone, as the app last reported it (tech §3.10)
    time_zone: str | None = None
    region_override: str | None = None
    theme_enabled: bool = False
    update_mode: UpdateMode = UpdateMode.AUTO
    shortcuts: dict[str, str] = Field(default_factory=dict)
    # Keys shown on buttons, on a computer
    keys_shown: bool = True
    # The size of the backups in your bucket to be warned at, in GB of 1000 MB, as storage is sold (tech §2.8)
    backup_limit_gb: int = DEFAULT_BACKUP_LIMIT_GB
    # How many weeks a replan places blocks in, this one included (tech §3.5)
    planning_weeks: int = 1
    # Of what you never get to (tech §3.13): how many are brought up a week, and under way at once at most
    slow_burn_a_week: int = 1
    slow_burn_under_way: int = 2
    # Which of the five kinds may notify you, and at most how many a day; None: no limit (tech §3.12)
    notify_decisions: bool = True
    notify_failures: bool = True
    notify_asked: bool = True
    notify_check_ins: bool = True
    notify_together: bool = True
    notify_limit: int | None = None
    # Never the paid one but by your choice (D181)
    web_search: WebSearch = WebSearch.JESS
    upkeep: Upkeep = Upkeep.WEEKLY
    # Looking back on a chat or a run for what to do better next time (D164)
    looks_back: bool = True


async def read_settings(session: AsyncSession) -> SettingsView:
    row = (await session.execute(select(UserSettings))).scalar_one_or_none()
    shortcuts = {s.action: s.key for s in (await session.execute(select(Shortcut).order_by(Shortcut.action))).scalars()}
    if row is None:
        return SettingsView(shortcuts=shortcuts)
    view = SettingsView.model_validate(row, from_attributes=True)
    return view.model_copy(update={"shortcuts": shortcuts})


class ChangeSettings(Command[SettingsView]):
    """Change the settings given; the others stay. `shortcuts`, when given, is the whole list of action → key."""

    command = "settings.change"
    name: Name | None = None
    home_place: HomePlace | None = None
    home_time_zone: TimeZone | None = None
    locale: Locale | None = None
    region_override: Region | None = None
    theme_enabled: bool = False
    update_mode: UpdateMode = UpdateMode.AUTO
    shortcuts: dict[Action, Key] = Field(default_factory=dict)
    keys_shown: bool = True
    backup_limit_gb: BackupLimit = DEFAULT_BACKUP_LIMIT_GB
    planning_weeks: PlanningWeeks = 1
    slow_burn_a_week: SlowBurnNumber = 1
    slow_burn_under_way: SlowBurnNumber = 2
    notify_decisions: bool = True
    notify_failures: bool = True
    notify_asked: bool = True
    notify_check_ins: bool = True
    notify_together: bool = True
    notify_limit: NotifyLimit | None = None
    web_search: WebSearch = WebSearch.JESS
    upkeep: Upkeep = Upkeep.WEEKLY
    looks_back: bool = True

    @field_validator("shortcuts")
    @classmethod
    def _one_action_per_key(cls, shortcuts: dict[str, str]) -> dict[str, str]:
        if len(set(shortcuts.values())) != len(shortcuts):
            msg = "Each key is used by one action at most"
            raise ValueError(msg)
        return shortcuts

    async def apply(self, session: AsyncSession) -> Done[SettingsView]:
        user_id = await require_user(session)
        current = await read_settings(session)
        given = self.model_dump(include=self.model_fields_set)
        changed = [name for name in LABELS if name in given and given[name] != getattr(current, name)]
        await _write(session, user_id, current, {k: v for k, v in given.items() if k != "shortcuts"})
        if "home_place" in changed and self.home_place is not None:
            # What happens at home follows. Its position is looked up again when home is next picked
            await session.execute(update(Place).where(Place.source == "home").values(address=self.home_place))
        if "shortcuts" in given:
            await _replace_shortcuts(session, user_id, current.shortcuts, self.shortcuts)
        summary = f"Changed settings: {', '.join(LABELS[name] for name in changed)}" if changed else "Changed settings"
        return Done(summary, await read_settings(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(
            session, cls(theme_enabled=True, shortcuts={"items.new": "n", "inbox.open": "i"}), actor=Actor.YOU
        )
        return cls(
            name="Alex",
            home_place="1 Example Street, Exampleton",
            home_time_zone="Europe/Paris",
            locale="fr-FR",
            region_override="FR",
            theme_enabled=False,
            update_mode=UpdateMode.ASK,
            keys_shown=False,
            backup_limit_gb=20,
            planning_weeks=2,
            slow_burn_a_week=2,
            slow_burn_under_way=3,
            notify_failures=False,
            notify_limit=5,
            web_search=WebSearch.PROVIDER,
            upkeep=Upkeep.MONTHLY,
            looks_back=False,
            # inbox.open goes, items.new takes its key, items.done is new
            shortcuts={"items.new": "i", "items.done": "d"},
        )


async def _write(session: AsyncSession, user_id: uuid.UUID, current: SettingsView, given: dict[str, Any]) -> None:
    values = current.model_dump(exclude={"shortcuts"}) | given
    statement = upsert(UserSettings).values(user_id=user_id, **values)
    await session.execute(statement.on_conflict_do_update(index_elements=["user_id"], set_=values))


class ReportDevice(Command[SettingsView]):
    """
    The language and time zone of the device the app runs on, as it reports them (tech §1.16, §3.10).

    Changes nothing, so records nothing, while they are the ones already known.
    """

    command = "settings.report_device"
    locale: Locale
    time_zone: TimeZone

    async def apply(self, session: AsyncSession) -> Done[SettingsView]:
        user_id = await require_user(session)
        known = await read_settings(session)
        given: dict[str, Any] = {"locale": self.locale, "time_zone": self.time_zone}
        if known.home_time_zone is None and known.time_zone not in {None, self.time_zone}:
            # It stood for home until now, which never moves without your yes
            given["home_time_zone"] = known.time_zone
        await _write(session, user_id, known, given)
        if known.time_zone != self.time_zone:
            from jess.commands.trips.device import device_moved  # noqa: PLC0415 - trips use the settings

            await device_moved(session, self.time_zone)
        return Done(
            f"Noted this device's language and time zone: {self.locale}, {self.time_zone}", await read_settings(session)
        )

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, cls(locale="en-GB", time_zone="Europe/London"), actor=Actor.SYSTEM)
        return cls(locale="fr-FR", time_zone="Europe/Paris")


async def _replace_shortcuts(
    session: AsyncSession, user_id: uuid.UUID, old: dict[str, str], new: dict[str, str]
) -> None:
    # Removed first, so a key moved to another action is free again when it is added
    gone = [action for action, key in old.items() if new.get(action) != key]
    if gone:
        await session.execute(delete(Shortcut).where(Shortcut.action.in_(gone)))
    added = [(action, key) for action, key in new.items() if old.get(action) != key]
    if added:
        rows = [{"id": uuid.uuid7(), "user_id": user_id, "action": a, "key": k} for a, k in added]
        await session.execute(insert(Shortcut), rows)


class KeepTheme(Command[SettingsView]):
    """
    Keep (tech §1.19): the draft became the live theme, which is on from now.

    Only the setting is recorded, so undo turns the theme off and never brings older files back. With the theme on
    already, nothing changes: the API records the Keep for Activity alone.
    """

    command = "theme.keep"

    async def apply(self, session: AsyncSession) -> Done[SettingsView]:
        user_id = await require_user(session)
        await _write(session, user_id, await read_settings(session), {"theme_enabled": True})
        return Done("Kept your theme and turned it on", await read_settings(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls()
