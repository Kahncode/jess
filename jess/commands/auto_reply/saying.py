"""An automatic reply on a card: its times where you are, who gets it, and the one that is there now."""

from datetime import datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from jess.commands.own_events.saying import day_name, plain
from jess.parsing.words import of_html
from shared.reply_contract import AutoReply

_SHOWN = 100
_MINUTE = timedelta(minutes=1)


class Audience(StrEnum):
    EVERYONE = "everyone"
    CONTACTS = "contacts"
    # Of a work account
    ORGANIZATION = "organization"


_WHO = {
    Audience.EVERYONE: "Everyone who writes to you",
    Audience.CONTACTS: "Only people in your contacts",
    Audience.ORGANIZATION: "Only people in your organization",
}


def who(audience: Audience) -> str:
    return _WHO[audience]


def moment(at: datetime, zone: ZoneInfo) -> str:
    """As "Wed 03/02/27, 00:00"."""
    local = at.astimezone(zone)
    return f"{day_name(local.date())}/{local:%y, %H:%M}"


def until(at: datetime, zone: ZoneInfo) -> str:
    """The last minute it answers: "Wed 10/02/27, 23:59", never the midnight after."""
    return moment(at - _MINUTE, zone)


def days(starts_at: datetime, ends_at: datetime, zone: ZoneInfo) -> str:
    """As "Wed 03/02 to Wed 10/02"."""
    first, last = starts_at.astimezone(zone).date(), (ends_at - _MINUTE).astimezone(zone).date()
    return day_name(first) if first >= last else f"{day_name(first)} to {day_name(last)}"


def answers_at(reply: AutoReply, now: datetime) -> bool:
    """It is on, and not over."""
    return reply.on and (reply.ends_at is None or reply.ends_at > now)


def words_of(reply: AutoReply) -> str:
    """What people read: the formatted text goes in place of the plain one."""
    return (of_html(reply.html) or reply.text).strip()


def said_now(reply: AutoReply, zone: ZoneInfo, now: datetime) -> str:
    """What is there, in a line."""
    if not answers_at(reply, now):
        return "None"
    ends = f"On until {until(reply.ends_at, zone)}" if reply.ends_at else "On, with no end"
    text = ": ".join(filter(None, (plain(reply.subject), plain(words_of(reply)))))
    text = text if len(text) <= _SHOWN else f"{text[: _SHOWN - 1].rstrip()}…"
    return f'{ends}: "{text}"' if text else ends
