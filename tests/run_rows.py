"""
The rows of the table of runs (tech §1.3, §1.4): what each kind of run that exists may use, run and send.

They are written out on purpose. A new kind of run, tool, command of a tool or way out fails `tests/test_run_table.py`
until its row says it.
"""

from collections.abc import Mapping

# Each tool, with the commands it runs
READS: dict[str, frozenset[str]] = dict.fromkeys(
    (
        "brain_read",
        "brain_search",
        "calendar_read",
        "days_read",
        "drive_find",
        "drive_read",
        "holidays_read",
        "items_read",
        "items_search",
        "labels_list",
        "people_find",
        "people_history",
        "plan_read",
        "project_files_list",
        "project_files_read",
        "read_source",
        "routines_read",
        "rules_read",
        "search_sources",
        "settings_read",
        "spaces_list",
        "time_off_read",
        "trips_read",
    ),
    frozenset[str](),
)
ITEMS = {
    "items_bring_back": {"items.bring_back"},
    "items_change": {"items.change"},
    "items_complete": {"items.complete"},
    "items_create": {"items.create", "items.note_area", "items.set_people", "objectives.add"},
    "items_drop": {"items.drop"},
    "items_set_aside": {"items.set_aside"},
    "items_set_blockers": {"items.link", "items.unlink"},
    "items_set_people": {"items.set_people"},
    "items_split": {"items.split"},
    "items_wait": {"items.wait"},
    "items_write_notes": {"items.save_body"},
    "labels_add_to_item": {"labels.add_to_item"},
    "labels_create": {"labels.create"},
    "labels_remove_from_item": {"labels.remove_from_item"},
    "labels_rename": {"labels.rename"},
}
ASKS = {
    "ask_user": {"decisions.raise"},
    "rules_propose_add": {"decisions.raise_approval"},
    "rules_propose_change": {"decisions.raise_approval"},
    "rules_propose_remove": {"decisions.raise_approval"},
    "settings_propose": {"decisions.raise_approval"},
}
# What Jess knows. Once a run read someone else's words, a correction, a deletion and the core facts are a card
BRAIN = {
    "brain_correct": {"brain.correct", "decisions.raise_approval"},
    "brain_forget": {"brain.forget", "decisions.raise_approval"},
    "brain_link": {"brain.link"},
    "brain_remember": {"brain.create_page", "brain.remember", "decisions.raise_approval", "people.start_page"},
}
# The way out of Jess: what these do is decided by the trust rules (`effects.request`)
OWN_EVENTS = dict.fromkeys(
    ("event_cancel", "event_change", "event_create", "event_invite", "event_move", "event_remove_guests"),
    frozenset({"effects.request", "own_events.record", "own_events.record_told"}),
)
WAY_OUT = OWN_EVENTS | dict.fromkeys(
    ("drive_change", "drive_create", "drive_delete", "drive_move", "drive_share"), frozenset({"effects.request"})
)
WAY_OUT |= {"website_do": frozenset({"effects.request"})}  # Each time on your yes, by a run of its own
WAY_OUT |= {"time_off_add": frozenset({"effects.request", "time_off.record"})}
PLAN = {  # Jess's own blocks, on its own calendar
    "blocks_move": {"blocks.move"},
    "blocks_unpin": {"blocks.unpin"},
    "holidays_work": {"holidays.work"},
    "plan_next_week": {"plan.next_week"},
    "plan_replan": {"decisions.raise", "plan.close_cards", "plan.write"},
}
# When a person can be reached, asked with a card, and how often to be in touch: only as you say, in a chat or a routine
OF_PEOPLE = {"people_keep_in_touch": {"people.keep_in_touch"}, "people_propose_hours": {"decisions.raise_approval"}}
# Where you are moves your hours, your routines and your reminders, so a trip is asked with a card, in a chat or a routine
TRIPS = dict.fromkeys(
    ("trips_propose_add", "trips_propose_change", "trips_propose_remove"), frozenset({"decisions.raise_approval"})
)
# A planning rule in your own words, asked with a card: only with words you wrote in the run's chat
OWN_RULES = {"rules_propose_own_words": {"decisions.raise_approval"}}
# What is still fine while you are off, in the same way
OWN_RULES |= {"time_off_propose_rules": {"decisions.raise_approval"}}
# What runs by itself changes on your yes. Only a chat asks, and never one that is a part of a routine
CHANGE_ROUTINES = {"routines_propose": {"decisions.raise_approval"}}
# The weekly review and the goals review are yours to settle: only in a chat, as you say there
REVIEW = {
    "goals_review_add_goal": {"reviews.add_year_goal"},
    "goals_review_end_goal": {"reviews.end_goal"},
    "goals_review_keep": {"reviews.keep_quarter"},
    "goals_review_open": {"reviews.open"},
    "goals_review_say": {"reviews.say_how_it_went"},
    "review_answer": {"reviews.answer"},
    "review_correct": {"reviews.correct"},
    "review_end": {"reviews.finish", "reviews.skip"},
    "review_keep_objectives": {"reviews.keep"},
    "review_open": {"reviews.open"},
    "review_plan": {"decisions.raise", "plan.close_cards", "plan.write"},
}
# Your mail, only in a chat: found, and written for you to approve. A message Jess can't send is a card
MAIL = {
    "mail_find": set[str](),
    "mail_write": {"decisions.raise", "effects.request"},
    "message_hand_off": {"decisions.raise"},
}
# Gmail's automatic reply, as you ask in a chat: always a card
AUTO_REPLY = dict.fromkeys(("mail_auto_reply", "mail_auto_reply_off"), frozenset({"effects.request"}))
# Starts the reader on a file or a thread, which proposes on a card
GO_THROUGH = {"sources_go_through": frozenset[str]()}
# Code and the files of the task, in the sandbox. None is a way out by itself: a program reaches the hosts you allowed
# alone, and only in a run that is given `web_download`. The one card is for more disk
CODE = dict.fromkeys(("code_git", "code_run", "files_add", "files_write"), frozenset({"decisions.raise_approval"})) | {
    "files_list": frozenset[str](),
    "files_read": frozenset[str](),
    "project_files_take": frozenset({"decisions.raise_approval"}),  # A file of its own project, put with the task's
}
# A file of its own project, a new version of one it read. Where others see it, and an answer to them: an effect
PROJECT_FILES = {
    "project_files_answer": frozenset({"effects.request"}),
    "project_files_save_asking": frozenset({"effects.request", "project_files.save"}),
    "project_files_save": frozenset({"project_files.save"}),
}
# To a service you allowed (D167). Never for a sub-run
REACHES = {
    "code_hosts": frozenset[str](),
    "code_propose_host": frozenset({"decisions.raise_approval"}),
    "files_keep": frozenset[str](),
    "web_download": frozenset({"decisions.raise_approval"}),
}
# The scripts Jess wrote, and what runs passed its checks. One reaches the hosts you allowed, or without a tool any it
# declares, and its cards are for a host you didn't allow yet, and one that can't be mended
SCRIPTS = {
    "scripts_find": frozenset[str](),
    "scripts_read": frozenset[str](),
    "scripts_run": frozenset({"decisions.raise", "decisions.raise_approval"}),
}
# Kept once it passed, or waits for you after someone else's words (`library.keep` refuses it then)
WRITES_SCRIPTS = {"scripts_write": frozenset({"decisions.raise_approval", "library.keep", "library.keep_draft"})}
# Ways of doing what needs judgment: reading one gives a run no other tool than these rows
SKILLS = {"skills_find": frozenset[str](), "skills_read": frozenset[str]()}
# In use at once, or waiting for you after someone else's words (`skills.write` refuses it then)
WRITES_SKILLS = {"skills_write": frozenset({"skills.write", "library.keep_draft"})}
# You said what a skill gave is wrong, in your own words
CORRECTS_SKILLS = {"skills_corrected": frozenset[str]()}
# The draft of your look alone, when you ask in a chat
# A list or the week opened on what you ask a chat to see, and kept once you say so there
VIEWS = {"views_show": {"views.keep"}}
THEME = {"theme_read": frozenset[str](), "theme_write": frozenset[str]()}
KEEP_IN_ROUTINE = {"routine_keep": {"routines.keep"}}

# The interview about how you write: a question, and a card with the page's changes. Nothing else, not even to read
INTERVIEW = {"writing_ask": {"decisions.raise"}, "writing_propose": {"decisions.raise_approval"}}

# Finds times to offer, and remembers them until they are answered. Never for a sub-run, which writes to nobody
OFFERS = {"calendar_free_times": frozenset[str]()}

# The tools of the servers you connected, in the run's space: a sub-run only reads, and a tried part gets none
SERVICE_READS = {"services.read": frozenset[str](), "services_find": frozenset[str]()}
SERVICE_ACTIONS = {"services.act": frozenset({"effects.request"})}
# The same, as a script calls them, by the grants of the run that started it: no model is told of it
SERVICES_IN_SCRIPTS = {"services_use": frozenset({"effects.request"})}

# A question for a researcher, which reads the web in this run's place. Never for a sub-run: it can't start another
LOOKS_UP = {"web_research": frozenset[str]()}
# How something connects, looked up by a researcher, and shown on a card: the yes is given in the app, where it signs in
CONNECTS = {"connections_find": frozenset[str](), "connections_propose": frozenset({"decisions.raise"})}
# Long work handed to a run of the background, with its own tools or fewer: only a chat does, so no work hands over any
HANDS_OVER = {"work_hand_over": frozenset[str]()}
# Work on a task, which only your words in a chat start
ON_TASKS = {"task_work": {"items.work"}}
# An import of the chat, started, paused, gone on with or stopped as you say there
IMPORTS = {
    "import_clean_up": {"effects.request"},
    "import_from_app": set[str](),
    "import_go": {"imports.stop"},
    "import_look": set[str](),
}
# The run that reads an app you connected, by its script: the app alone, never an action (test_import_from_apps_security.py)
APP_IMPORTER: Tools = dict.fromkeys(
    ("import_app_keep", "import_app_read", "import_app_save", "import_app_where"), frozenset[str]()
)
# A page, or a read of a service, watched until something happens there. The script is written by a run of its own
TELLS_WHEN = {"tell_me_when": {"conditions.watch"}}
# A goal's number, as you say it in a chat, where its page or service is one you gave. And what serves it
GOALS = {
    "goals_add_reading": {"measures.add_reading"},
    "goals_read": set[str](),
    "goals_serve": {"items.link", "items.unlink"},
}
MEASURES = {"goals_measure": {"measures.remove", "measures.set"}}
# The run that looks at a dump and groups it: its two tools read that dump, and nothing leaves (test_importing_security.py)
IMPORTER: Tools = dict.fromkeys(("import_list", "import_read"), frozenset[str]())
# The researcher: it reads what anyone wrote, so it has nothing of yours, not even to read
# Of what you connected, the tools you chose to search the web with, which only read
RESEARCHER: Tools = dict.fromkeys(("services.search", "web_open", "web_search"), frozenset[str]())

type Tools = Mapping[str, set[str] | frozenset[str]]
SUB_RUN: Tools = READS | ITEMS | CODE | SCRIPTS | SKILLS | SERVICE_READS | SERVICES_IN_SCRIPTS
ADDS = WRITES_SCRIPTS | WRITES_SKILLS | CONNECTS
UNWATCHED: Tools = (
    SUB_RUN | ASKS | BRAIN | WAY_OUT | OFFERS | REACHES | ADDS | SERVICE_ACTIONS | LOOKS_UP | PROJECT_FILES
)
# With your words in it
WATCHED: Tools = UNWATCHED | PLAN | OF_PEOPLE | TRIPS | OWN_RULES | CORRECTS_SKILLS
ON_A_WEBSITE: Tools = {"browser": frozenset[str]()}  # The run your yes starts (test_websites.py)
# A script's own calls: these alone, of those it declares and the run that started it has. No program, and no file of
# the task: its hosts are declared, never asked for by it
IN_SCRIPTS: Tools = (
    READS
    | ITEMS
    | ASKS
    | BRAIN
    | {name: each for name, each in WAY_OUT.items() if name != "website_do"}
    | OFFERS
    | PLAN
    | OF_PEOPLE
    | TRIPS
    | CHANGE_ROUTINES
    | REVIEW
    | KEEP_IN_ROUTINE
    | MAIL
    | GO_THROUGH
    | SERVICES_IN_SCRIPTS
    | APP_IMPORTER
    | GOALS
)
# In a chat of another agent, only what is in the spaces of its key: nothing of Drive
AGENTS_CHAT = (
    dict.fromkeys(
        ("calendar_read", "items_read", "items_search", "mail_find", "read_source", "search_sources", "spaces_list"),
        frozenset[str](),
    )
    | {"ask_user": ASKS["ask_user"], "mail_write": MAIL["mail_write"]}
    | OWN_EVENTS
    | LOOKS_UP
    | SERVICE_READS
    | SERVICE_ACTIONS
)
YOURS_THERE = ITEMS.keys() - {
    "items_set_blockers",
    "items_set_people",
    "items_split",
    "labels_add_to_item",
    "labels_create",
    "labels_remove_from_item",
    "labels_rename",
}
AS_THE_KEY = {
    "agent_add_task": {"agents.add_item", "decisions.raise"},
    "agent_finish_task": {"items.complete"},
    "agent_update_task": {"agents.update_item", "decisions.raise"},
}
# An agent's run, by what started it. `answer` goes on with the tools of the run that asked (test_background_agents.py)
AGENT_RUNS: dict[str, Tools | None] = {
    "chat": WATCHED
    | CHANGE_ROUTINES
    | REVIEW
    | MAIL
    | AUTO_REPLY
    | GO_THROUGH
    | HANDS_OVER
    | ON_TASKS
    | THEME
    | VIEWS
    | IMPORTS
    | TELLS_WHEN
    | GOALS
    | MEASURES,
    # A part of your own in a routine, by itself or as a chat
    "routine_part": WATCHED | KEEP_IN_ROUTINE,
    "part_try": READS,  # A part tried before it is saved: it changes nothing
    "wake": UNWATCHED,
    "test_fire": UNWATCHED,
    "background": UNWATCHED,
    "run": SUB_RUN,
    "answer": None,
}
# A run with a purpose of its own: a chat's turn, by what the chat is for, and a sub-run
OF_THEIR_OWN: dict[str, Tools] = {
    "interview": INTERVIEW,
    "researcher": RESEARCHER,
    "import": IMPORTER,
    "notes_finder": SERVICE_READS,  # It looks for a meeting's notes in one connected service
    "import_app": APP_IMPORTER,
    "website": ON_A_WEBSITE,
    # In a chat of another agent of yours: what you ask for there, and what it asks for, as its key's own
    "agents_chat": AGENTS_CHAT | {name: each for name, each in ITEMS.items() if name in YOURS_THERE},
    "agent": AGENTS_CHAT | AS_THE_KEY,
}
