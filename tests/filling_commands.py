"""
The commands whose examples put a row in every table of user data that commands write.

Every command's example runs in `tests/test_commands.py`: all of them again, in one transaction, take as long as a test
may on a busy machine. A new table needs one of its commands here: `tests/test_user_data.py` fails for one left empty.
"""

FILLING_COMMANDS = (
    "agreement.save_soul",
    "backups.delete_old",
    "blocks.follow_google",
    "calendars.keep_jess_calendar",
    "captures.skip",
    "captures.sort",
    "connections.look_back",
    "costs.set_limit",
    "effects.approve",
    "effects.decline",
    "injection.answer",
    "items.note_area",
    "items.set_hours",
    "items.split",
    "mail.close_meeting",
    "mail.correct",
    "mail.record_move",
    "models.set_role",
    "onboarding.finish",
    "own_events.record",
    "people.add_address",
    "people.ask_in_touch",
    "people.claim_address",
    "plan.write",
    "rituals.keep",
    "routines.pause",
    "series.set",
    "settings.change",
    "travel.change_rules",
    "travel.follow_google",
    "trust.set_rule",
    "updates.offer",
    "writing.add_part",
)
