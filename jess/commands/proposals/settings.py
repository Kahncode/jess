"""A change to your settings, proposed: the yes makes exactly the change on the card."""

from typing import Any, Self

from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Command, Done
from jess.commands.proposals.asking import ChangedSinceAskedError, propose
from jess.commands.settings import (
    LABELS,
    BackupLimit,
    ChangeSettings,
    HomePlace,
    Locale,
    Name,
    NotifyLimit,
    PlanningWeeks,
    Region,
    SettingsView,
    SlowBurnNumber,
    TimeZone,
    UpdateMode,
    Upkeep,
    read_settings,
)

_FACT_LENGTH = 200


class SettingsWanted(BaseModel):
    """The settings to change, those given alone. A name, a place, a region or a limit given as null is cleared."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    name: Name | None = None
    home_place: HomePlace | None = None
    home_time_zone: TimeZone | None = None
    locale: Locale | None = None
    region_override: Region | None = None
    theme_enabled: bool = False
    update_mode: UpdateMode = UpdateMode.AUTO
    keys_shown: bool = True
    backup_limit_gb: BackupLimit = 5
    planning_weeks: PlanningWeeks = 1
    slow_burn_a_week: SlowBurnNumber = 1
    slow_burn_under_way: SlowBurnNumber = 2
    notify_decisions: bool = True
    notify_failures: bool = True
    notify_asked: bool = True
    notify_check_ins: bool = True
    notify_together: bool = True
    # Null: no limit
    notify_limit: NotifyLimit | None = None
    # How often the scripts and skills are kept in order
    upkeep: Upkeep = Upkeep.WEEKLY

    @model_validator(mode="after")
    def _something(self) -> Self:
        if not self.model_fields_set:
            msg = "Name at least one setting to change"
            raise ValueError(msg)
        return self


class ApprovedSettings(Command[SettingsView]):
    """The change on the card. Refused when one of these settings isn't as the card said it was."""

    command = "proposals.change_settings"
    # By the setting's name: only those that change
    was: dict[str, Any]
    to: dict[str, Any]

    @model_validator(mode="after")
    def _valid(self) -> Self:
        if self.was.keys() != self.to.keys():
            msg = "Each setting has what it was and what it becomes"
            raise ValueError(msg)
        SettingsWanted.model_validate(self.to)
        return self

    async def apply(self, session: AsyncSession) -> Done[SettingsView]:
        now = (await read_settings(session)).model_dump(mode="json")
        if any(now[name] != value for name, value in self.was.items()):
            raise ChangedSinceAskedError
        return await ChangeSettings.model_validate(self.to).apply(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        now = await read_settings(session)
        return cls(was={"planning_weeks": now.planning_weeks}, to={"planning_weeks": 3})


class SettingsKind(ApprovalKind):
    name = "proposals.settings"
    own_times = ("expires_at",)
    undated = "Nothing changes until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, ApprovedSettings):
            msg = f"{self.name} approves a change to the settings"
            raise TypeError(msg)
        facts = [
            Fact(label=LABELS[name].capitalize(), value=f"{_said(action.was[name])} → {_said(to)}"[:_FACT_LENGTH])
            for name, to in action.to.items()
        ]
        return ApprovePayload(title="Change your settings?", facts=facts, yes_label="Change", no_label="Keep as is")


def _said(value: object) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    return "not set" if value is None else str(value)


SETTINGS = register_kind(SettingsKind())


async def propose_settings(session: AsyncSession, wanted: SettingsWanted) -> DecisionView | None:
    """Ask for this change. None when there is nothing to ask: it is so already, or you said no."""
    now = (await read_settings(session)).model_dump(mode="json")
    to = wanted.model_dump(mode="json", include=wanted.model_fields_set)
    to = {name: value for name, value in sorted(to.items()) if now[name] != value}
    if not to:
        return None
    action = ApprovedSettings(was={name: now[name] for name in to}, to=to)
    return await propose(session, SETTINGS, action, ",".join(to))
