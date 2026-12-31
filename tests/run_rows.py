"""
The rows of the table of runs (tech §1.3, §1.4): what each kind of run that exists may use, run and send.

They are written out on purpose. A new kind of run, tool, command of a tool or way out fails `tests/test_run_table.py`
until its row says it.
"""

from collections.abc import Mapping
from dataclasses import dataclass

# Each tool, with the commands it runs
READS: dict[str, frozenset[str]] = dict.fromkeys(
    (
        "brain_read",
        "brain_search",
        "calendar_read",
        "days_read",
        "drive_find",
        "drive_read",
        "items_read",
        "items_search",
        "labels_list",
        "people_find",
        "people_history",
        "plan_read",
        "read_source",
        "routines_read",
        "rules_read",
        "search_sources",
        "settings_read",
        "spaces_list",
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
# Jess's own blocks, on its own calendar
PLAN = {
    "blocks_move": {"blocks.move"},
    "blocks_unpin": {"blocks.unpin"},
    "plan_next_week": {"plan.next_week"},
    "plan_replan": {"decisions.raise", "plan.close_cards", "plan.write"},
}
# When a person can be reached, asked with a card, and how often to be in touch: only as you say, in a chat or a routine
OF_PEOPLE = {"people_keep_in_touch": {"people.keep_in_touch"}, "people_propose_hours": {"decisions.raise_approval"}}
# A planning rule in your own words, asked with a card: only with words you wrote in the run's chat
OWN_RULES = {"rules_propose_own_words": {"decisions.raise_approval"}}
# What runs by itself changes on your yes. Only a chat asks, and never one that is a part of a routine
CHANGE_ROUTINES = {"routines_propose": {"decisions.raise_approval"}}
# The weekly review is yours to settle: only in a chat, as you say there
REVIEW = {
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
# Starts the reader on a file or a thread, which proposes on a card
GO_THROUGH = {"sources_go_through": frozenset[str]()}
# Code and the files of the task, in the sandbox. None is a way out by itself: a program reaches the hosts you allowed
# alone, and only in a run that is given `web_download`. The one card is for more disk
CODE = dict.fromkeys(("code_git", "code_run", "files_add", "files_write"), frozenset({"decisions.raise_approval"})) | {
    "files_list": frozenset[str](),
    "files_read": frozenset[str](),
}
# To a service you allowed (D167). Never for a sub-run
REACHES = {
    "code_hosts": frozenset[str](),
    "code_propose_host": frozenset({"decisions.raise_approval"}),
    "files_keep": frozenset[str](),
    "web_download": frozenset({"decisions.raise_approval"}),
}
# The scripts Jess wrote, and what runs passed its checks. One reaches the hosts you allowed, or without a tool any it
# declares, and its card is for a host you didn't allow yet
SCRIPTS = {
    "scripts_find": frozenset[str](),
    "scripts_read": frozenset[str](),
    "scripts_run": frozenset({"decisions.raise_approval"}),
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
# Long work handed to a run of the background, with its own tools or fewer: only a chat does, so no work hands over any
HANDS_OVER = {"work_hand_over": frozenset[str]()}
# The researcher: it reads what anyone wrote, so it has nothing of yours, not even to read
RESEARCHER: Tools = dict.fromkeys(("web_open", "web_search"), frozenset[str]())

type Tools = Mapping[str, set[str] | frozenset[str]]
SUB_RUN: Tools = READS | ITEMS | CODE | SCRIPTS | SKILLS | SERVICE_READS | SERVICES_IN_SCRIPTS
UNWATCHED: Tools = (
    SUB_RUN | ASKS | BRAIN | WAY_OUT | OFFERS | REACHES | WRITES_SCRIPTS | WRITES_SKILLS | SERVICE_ACTIONS | LOOKS_UP
)
# With your words in it
WATCHED: Tools = UNWATCHED | PLAN | OF_PEOPLE | OWN_RULES | CORRECTS_SKILLS
# A script's own calls: these alone, of those it declares and the run that started it has. No program, and no file of
# the task: its hosts are declared, never asked for by it
IN_SCRIPTS: Tools = (
    READS
    | ITEMS
    | ASKS
    | BRAIN
    | WAY_OUT
    | OFFERS
    | PLAN
    | OF_PEOPLE
    | CHANGE_ROUTINES
    | REVIEW
    | KEEP_IN_ROUTINE
    | MAIL
    | GO_THROUGH
    | SERVICES_IN_SCRIPTS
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
    "chat": WATCHED | CHANGE_ROUTINES | REVIEW | MAIL | GO_THROUGH | HANDS_OVER | THEME,
    # A part of your own in a routine, by itself or as a chat
    "routine_part": WATCHED | KEEP_IN_ROUTINE,
    # A part tried before it is saved: it changes nothing
    "part_try": READS,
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
    # In a chat of another agent of yours: what you ask for there, and what it asks for, as its key's own
    "agents_chat": AGENTS_CHAT | {name: each for name, each in ITEMS.items() if name in YOURS_THERE},
    "agent": AGENTS_CHAT | AS_THE_KEY,
}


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
    ("captures.sort_run", "yours"): ModelRun(frozenset({"captures.sort"})),
    # The reader (tech §1.3): private data beside someone else's words
    ("captures.sort_run", "shared"): ModelRun(frozenset({"captures.propose"}), tainted=True),
    ("items.split_run", "yours"): ModelRun(frozenset({"items.split"})),
    ("agreement.read_strict", "yours"): ModelRun(frozenset({"decisions.raise"})),
    # A routine's first lines, from its rows
    ("routines.word_run", "yours"): ModelRun(frozenset()),
    # A fix for a skill that went wrong twice: a draft, which waits for you
    ("skills.fix_run", "yours"): ModelRun(frozenset({"library.keep_draft"})),
    # The same, from what a run gave after reading someone else's words
    ("skills.fix_run", "shared"): ModelRun(frozenset({"library.keep_draft"}), tainted=True),
    # The upkeep of the scripts and the skills, which are Jess's own: what changes how one works is a draft
    ("library.upkeep_scripts_run", "yours"): ModelRun(frozenset({"library.keep", "library.keep_draft"})),
    ("library.upkeep_skills_run", "yours"): ModelRun(frozenset({"library.keep", "library.keep_draft", "skills.merge"})),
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
    # A reply you allowed: whether it is sent is decided by the trust rules, and the card of a draft sends nothing
    ("mail.write_run", "shared"): ModelRun(frozenset({"effects.request", "decisions.raise"}), tainted=True),
    # Which of your emails wait for an answer: it leaves nothing but that
    ("mail.asks_run", "shared"): ModelRun(frozenset(), tainted=True),
    # An email that asks again: always a card
    ("mail.chase_run", "shared"): ModelRun(frozenset({"effects.request", "decisions.raise"}), tainted=True),
    # What you changed in a draft: a line to offer for your page
    ("mail.learn_run", "shared"): ModelRun(frozenset({"decisions.raise"}), tainted=True),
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
OF_SKILLS = {"skills.fix_run"}  # tests/test_skills_in_routines.py
OF_UPKEEP = {"library.upkeep_scripts_run", "library.upkeep_skills_run"}  # tests/test_upkeep.py
# The two of a file, one after the other
OF_SOURCES = {"sources.read_run", "sources.go_run"}
TESTED_APART = OF_MAIL | OF_SKILLS | OF_UPKEEP | OF_SOURCES  # each has a test of its own
# Agents' runs whose job isn't a routine's or a chat's own: their tools are those of the `routine` and `part_try` rows,
# and for the work of a chat, those of the `background` row that its turn had too (test_handed_work_security.py). The one
# that reads an API's description has none, and starts a researcher (test_apis.py)
AGENT_JOBS = {"routines.part_run", "routines.try_run", "chats.work", "connections.describe_api"}
