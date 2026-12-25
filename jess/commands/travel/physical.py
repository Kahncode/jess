"""
Whether an event's place is somewhere to go (features §7), and the address Google Maps is asked about.

The words may be someone else's: they are only ever cut down here, and sent to Google Maps as an address (tech §1.3).
"""

import re

# A place written after a link or a room, as calendars join them
_SEPARATORS = re.compile(r"[;\n|]+")
_LINK = re.compile(r"\S*(?:://|www\.)\S*|\b[\w.-]+\.(?:com|net|org|us|io)/\S*", re.IGNORECASE)
# Words that only say how to call in, and those that come with them
_ONLINE = re.compile(
    r"\b(?:microsoft|teams|zoom|google|meet|webex|skype|slack|whatsapp|facetime|hangouts?|online|remote|virtual|video"
    r"|phone|telephone|tel|téléphone|telefoon|telefon|call|tbd|tbc|meeting|conference|by|on|via|over|the|a|in|id|link)\b",
    re.IGNORECASE,
)
# "Room 4.12", "Salle Magritte", "4th floor", or a room of an organization's calendar: "HQ-3-Magritte (8)"
_ROOM = re.compile(
    r"\b(?:\w*room|salle|local|\w*zaal|\w*raum|sala|floor|étage|verdieping|stock|desk|bureau)\b|\(\d{1,3}\)",
    re.IGNORECASE,
)
_LONGEST = 300


def physical_place(words: str) -> str | None:
    """The address in an event's place. None for a link, a phone number or a room: there is nowhere to go."""
    for part in _SEPARATORS.split(words):
        cleaned = " ".join("".join(c if c.isprintable() else " " for c in _LINK.sub(" ", part)).split())
        named = [each.strip() for each in cleaned.split(",")]
        # "Rue Haute 12, room 3" is the street; a room alone is nowhere in particular
        there = [each for each in named if each and not _ROOM.search(each)]
        address = ", ".join(there).strip(" ,-")
        if any(char.isalpha() for char in _ONLINE.sub("", address)):
            return address[:_LONGEST]
    return None
