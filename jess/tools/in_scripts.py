"""
Which of Jess's tools a script may have (tech §1.4, §4.6; D166), and what each reads, in the words of a card.

A script calls them over the connection Jess opened to run it, and each call goes through the executor of the run that
started it. It has those it declares, and never one that run hasn't.
"""

from collections.abc import Iterable

from jess.tools.registry import TOOLS, Tool

# A program of its own, inside another's: a script is one. The task's files are in the folder it starts in
_NEVER = frozenset(
    {
        # No chat of another agent runs a script
        "agent_add_task",
        "agent_finish_task",
        "agent_update_task",
        "code_git",
        "code_hosts",
        "code_propose_host",
        "code_run",
        "files_add",
        "files_keep",
        "files_list",
        "files_read",
        "files_write",
        # A dump is for the run that groups it alone, and going through one is the user's to start
        "import_clean_up",
        "import_from_app",
        "import_go",
        "import_list",
        "import_look",
        "import_read",
        # With the user's words in a chat
        "mail_auto_reply",
        "mail_auto_reply_off",
        # With the user's words in a chat, and a script of its own
        "project_files_answer",
        "project_files_save",
        "project_files_save_asking",
        "project_files_take",
        "rules_propose_own_words",
        "scripts_find",
        "scripts_read",
        "scripts_run",
        "scripts_write",
        # Guidance is for a model, and so is the look the user asks a chat for
        "skills_corrected",
        "skills_find",
        "skills_read",
        "skills_write",
        # With the user's words in a chat
        "task_work",
        "theme_read",
        "theme_write",
        "time_off_propose_rules",
        # It opens a screen for the user, who asks a chat
        "views_show",
        "web_download",
        # A run of its own is the model's to start, and what it found is the model's to choose from
        "connections_find",
        "connections_propose",
        "work_hand_over",
        # A question for the web is the run's own to ask, and its two tools are the researcher's alone
        "web_open",
        "web_research",
        "web_search",
        # What is done on a website is the model's to ask for, and the browser is one run's alone
        "browser",
        "website_do",
        # For a model that looks for a tool: a script names its own, for `services_use`
        "services_find",
        # Those of the interview, which runs no script
        "writing_ask",
        "writing_propose",
        # It names a page to read from then on, as the user says in a chat
        "goals_measure",
        # It writes a script itself, for what the user asks a chat
        "tell_me_when",
    }
)
# By how the names of tools start
_READS = {
    "ask_": "your answers",
    "blocks_": "your plan",
    "brain_": "the Brain",
    "calendar_": "your calendars",
    "days_": "your calendars",
    "drive_": "your Drive",
    "event_": "your calendars",
    "goals_": "your goals",
    "import_app_": "an app you connected",
    "items_": "your tasks",
    "labels_": "your labels",
    "mail_": "your mail",
    "message_": "your mail",
    "people_": "the people you know",
    "plan_": "your plan",
    "project_files_": "the files of your projects",
    "read_source": "your files",
    "review_": "your reviews",
    "routine": "your routines",
    "rules_": "your settings",
    "search_sources": "your files",
    "settings_": "your settings",
    "sources_": "your files",
    "spaces_": "your labels",
    "time_off_": "your calendars",
    "trips_": "your trips",
}
# Every script with a tool starts in their folder
_TASK_FILES = "the files of its task"


def for_scripts() -> list[Tool]:
    return [TOOLS[name] for name in sorted(TOOLS.keys() - _NEVER)]


def may_be_in_scripts(name: str) -> bool:
    return name not in _NEVER


def reads(tools: Iterable[str]) -> str:
    """What a script with these can read: "Your mail, your tasks, the files of its task"."""
    found = {
        next((words for start, words in _READS.items() if each.startswith(start)), "the services you connected")
        for each in tools
    }
    said = ", ".join([*sorted(found), _TASK_FILES])
    return said[0].upper() + said[1:]
