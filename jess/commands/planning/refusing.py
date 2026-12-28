"""Why nothing was planned, in Activity's words."""

from jess.commands.planning.result import Refusal, WhyRefused

_WORDS = {
    WhyRefused.CALENDAR_UNREAD: "A calendar couldn't be read, so nothing was planned",
    WhyRefused.NO_TIME_ZONE: "Your home time zone isn't set",
    WhyRefused.NO_JESS_CALENDAR: "The Jess calendar isn't set up",
    WhyRefused.WRITE_FAILED: "The Jess calendar couldn't be written",
    WhyRefused.KEPT_CHANGING: "Something changed each time while I was planning",
    WhyRefused.NO_LONGER_FREE: "That time is no longer free",
    WhyRefused.FAILED: "Something unexpected stopped it",
}


def why_words(refusal: Refusal) -> str:
    """With each calendar that couldn't be read."""
    return _WORDS[refusal.why] + "".join(f"; {each.calendar or each.account}" for each in refusal.unread)
