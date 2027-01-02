"""
The rows of the runs of one typed answer (tech §1.3), beside those of agents' runs in `tests/run_rows.py`.

Written out on purpose, as those are: a new one fails `tests/test_run_table.py` until its row says what it may run.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelRun:
    """One typed answer of a model: no tool, no way out, and the commands its code runs with the answer."""

    commands: frozenset[str]
    tainted: bool = False


MODEL_RUNS = {
    # The reader: all it does is write down the text of a file
    ("sources.read_run", "shared"): ModelRun(frozenset(), tainted=True),
    # It goes through one: what it finds is proposed, and only what you allowed is added
    ("sources.go_run", "shared"): ModelRun(frozenset({"sources.propose"}), tainted=True),
    # It looks for a meeting's notes: they become a source, and what looks in a service is a sub-run of its own
    ("meetings.look_run", "shared"): ModelRun(frozenset(), tainted=True),
    # It goes through one part of a dump: what it finds is proposed
    ("imports.part_run", "shared"): ModelRun(frozenset({"imports.propose"}), tainted=True),
    # It writes again a script or a skill of a dump: a draft, which code puts in use once it passed its checks
    ("imports.write_run", "shared"): ModelRun(frozenset({"library.keep_draft"}), tainted=True),
    ("captures.sort_run", "yours"): ModelRun(frozenset({"captures.sort"})),
    # The reader (tech §1.3): private data beside someone else's words
    ("captures.sort_run", "shared"): ModelRun(frozenset({"captures.propose"}), tainted=True),
    ("items.split_run", "yours"): ModelRun(frozenset({"items.split"})),
    # A look for work to offer: code raises its card, or begins what you allow (`tests/test_work_offers_security.py`)
    ("work.look_run", "yours"): ModelRun(frozenset({"work.offer"})),
    ("work.look_run", "shared"): ModelRun(frozenset({"work.offer"}), tainted=True),
    ("agreement.read_strict", "yours"): ModelRun(frozenset({"decisions.raise"})),
    # A routine's first lines, from its rows
    ("routines.word_run", "yours"): ModelRun(frozenset()),
    # A fix for a skill that went wrong twice, in use at once, or the card once three didn't help
    ("skills.fix_run", "yours"): ModelRun(frozenset({"skills.write", "decisions.raise"})),
    # The second try, from what a run gave after reading someone else's words: a draft, which waits for you
    ("skills.fix_run", "shared"): ModelRun(frozenset({"library.keep_draft"}), tainted=True),
    # The upkeep of the scripts and the skills, which are Jess's own: in use once checked
    ("library.upkeep_scripts_run", "yours"): ModelRun(frozenset({"library.keep"})),
    ("library.upkeep_skills_run", "yours"): ModelRun(frozenset({"library.keep", "skills.merge", "skills.write"})),
    # A planning rule in your own words that broke: a fix that widens nothing, told nothing of what broke it
    ("scripts.mend_rule", "yours"): ModelRun(frozenset({"library.mend"})),
    # Whether you asked for the same before, from your words alone: a question at most
    ("chats.same_task", "yours"): ModelRun(frozenset({"decisions.raise"})),
    # Whether an event you wrote looks like time off: a question at most
    ("time_off.look_run", "yours"): ModelRun(frozenset({"decisions.raise"})),
    # Your automatic reply once your time off moved: always a card
    ("auto_reply.follow_run", "yours"): ModelRun(frozenset({"effects.request", "auto_reply.close_cards"})),
    # Whether a task is of a kind that may ask for your time off: it leaves nothing but that
    ("time_off.kind_run", "shared"): ModelRun(frozenset(), tainted=True),
    # What is still fine while you are off, from your words: a card, which sets nothing before your yes
    ("time_off.rules_run", "yours"): ModelRun(frozenset({"decisions.raise_approval"})),
    # What to do better next time. After someone else's words, a draft
    ("runs.look_back", "yours"): ModelRun(frozenset({"library.keep", "skills.write"})),
    ("runs.look_back", "shared"): ModelRun(frozenset({"library.keep_draft"}), tainted=True),
    # The brain, a group of pages at a time: what it changes is Jess's own, and it asks on the page about the rest
    ("brain.tidy_run", "yours"): ModelRun(frozenset({"brain.merge_pages", "brain.mend_link", "brain.ask_which"})),
    # Someone else's claims among its facts: the same, and none of it makes a claim something you said
    ("brain.tidy_run", "shared"): ModelRun(
        frozenset({"brain.merge_pages", "brain.mend_link", "brain.ask_which"}), tainted=True
    ),
    # Your sent emails: what it saw is for the interview, never for the page
    ("writing.read_sent", "yours"): ModelRun(frozenset()),
    # The reader again: what it files away is decided by the trust rules
    ("mail.sort_run", "shared"): ModelRun(
        frozenset(
            {"mail.propose", "effects.request", "decisions.raise", "mail.close_meeting", "own_events.record_told"}
        ),
        tainted=True,
    ),
    # The reader once more: all it leaves is the notes, which no command writes and no tool answers
    ("calendar.notes_run", "shared"): ModelRun(frozenset(), tainted=True),
    # Your travel events read for trips: a card, or one of its own closed (tests/test_trips_security.py)
    ("trips.look_run", "shared"): ModelRun(frozenset({"decisions.raise", "trips.close_cards"}), tainted=True),
    # Your tasks read before a trip: some wait until you are home, and a card says which (tests/test_trips_security.py)
    ("trips.wait_run", "shared"): ModelRun(frozenset({"trips.hold", "decisions.raise"}), tainted=True),
    # A reply you allowed: whether it is sent is decided by the trust rules, and the card of a draft sends nothing
    ("mail.write_run", "shared"): ModelRun(frozenset({"effects.request", "decisions.raise"}), tainted=True),
    # Which of your emails wait for an answer: it leaves nothing but that
    ("mail.asks_run", "shared"): ModelRun(frozenset(), tainted=True),
    # An email that asks again: always a card
    ("mail.chase_run", "shared"): ModelRun(frozenset({"effects.request", "decisions.raise"}), tainted=True),
    # What you changed in a draft: a line to offer for your page
    ("mail.learn_run", "shared"): ModelRun(frozenset({"decisions.raise"}), tainted=True),
    # A look at a page or a service: it tells you once, or says that it can't tell. The script is another run's to write
    ("conditions.look", "shared"): ModelRun(
        frozenset({"conditions.fire", "conditions.tells_again", "decisions.raise", "library.keep_watch"}), tainted=True
    ),
    # How to measure a goal you added: a card, which sets nothing before your yes
    ("goals.propose", "yours"): ModelRun(frozenset({"decisions.raise"})),
    ("goals.propose", "shared"): ModelRun(frozenset({"decisions.raise"}), tainted=True),
    # A look at the number of a goal: a reading of that one alone. The script is another run's to write
    ("measures.look", "shared"): ModelRun(frozenset({"measures.keep_read", "library.keep_watch"}), tainted=True),
}

# Those that need an account
OF_MAIL = {
    "mail.sort_run",
    "mail.write_run",
    "mail.learn_run",
    "mail.asks_run",
    "mail.chase_run",
    "writing.read_sent",
    "calendar.notes_run",
}
# test_skills_in_routines.py, test_rule_repairs.py, test_asked_again.py and test_looking_back.py
OF_ITS_WORK = {"skills.fix_run", "scripts.mend_rule", "chats.same_task", "runs.look_back"}
# Those of the weekly upkeep: tests/test_upkeep.py
OF_UPKEEP = {"library.upkeep_scripts_run", "library.upkeep_skills_run"}
# The two of a file, one after the other
OF_SOURCES = {"sources.read_run", "sources.go_run"}
# Those of a dump: tests/test_importing_security.py, and tests/test_importing_work_security.py
OF_IMPORTS = {"imports.part_run", "imports.write_run"}
# That of the notes after a meeting: tests/test_after_meetings_security.py
OF_MEETINGS = {"meetings.look_run"}
# That of a watch, with the one that mends its script: tests/test_watching.py
OF_WATCHES = {"conditions.look"}
# Those of your time off: tests/test_time_off_found.py, tests/test_time_off_rules.py and tests/test_auto_reply.py
OF_TIME_OFF = {"time_off.look_run", "time_off.kind_run", "time_off.rules_run", "auto_reply.follow_run"}
# Those of your trips: tests/test_trips_security.py
OF_TRIPS = {"trips.look_run", "trips.wait_run"}
# Those of goals: tests/test_goal_measures.py
OF_GOALS = {"goals.propose", "measures.look"}
# Each has a test of its own, not the one of the others
TESTED_APART = (
    OF_MAIL
    | OF_ITS_WORK
    | OF_UPKEEP
    | OF_SOURCES
    | OF_IMPORTS
    | OF_WATCHES
    | OF_MEETINGS
    | OF_TIME_OFF
    | OF_TRIPS
    | OF_GOALS
)
# Agents' runs whose job isn't a routine's or a chat's own: their tools are those of the `routine` and `part_try` rows,
# and of the `background` row for a chat's work and a task's, less what each may not (test_handed_work_security.py,
# test_task_work_security.py). The one that groups an import has those of the `import` row, and the two that look up how
# something connects none, as they start a researcher: test_apis.py, test_finding_connections.py. So does the one that looks something up before a task,
# a model's own run with no tool: test_task_research.py. The one that reads an app you connected has none either: its
# script's only read that app (test_import_from_apps_security.py)
AGENT_JOBS = {
    "routines.part_run",
    "routines.try_run",
    "chats.work",
    "items.work",
    "items.research",
    "connections.describe_api",
    "connections.find",
    "imports.group_run",
    "imports.fetch_run",
}
