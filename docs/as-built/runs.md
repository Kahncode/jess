# Runs of models and agents

What an agent's run is, whatever it does: the [chat](chat.md) has the loop that calls a [model](models.md), and the
questions of a run. How to write one, or a tool: [the guide](../guides/agent-runs.md) (tech §1.4, §1.5, §1.8;
`jess/commands/runs/`, `jess/tools/`; migration 0044).

- **The record:** a run of kind `model` or `agent` is a row of `runs`, with what started it (`chat`, `background`,
  `routine_part` for a [part of your own](routines.md#a-run), `part_try` for
  [one tried before it is saved](routines.md#trying-a-part), `run` for one another run started, `answer` for one that
  goes on from [your answer](chat.md#questions), or a routine's wake or test-fire), its parent, the item it is about,
  the tools granted, whether it read untrusted content (`tainted`) and its cost in dollars.
  - Work a [chat handed over](chat.md#work-in-the-background) is a `background` run whose `works_for_id` is that chat;
    Jess's [work on a task](own-tasks.md) is one whose `item_id` is that task.
  - A run [another agent](agent-keys.md#talking-to-jess) asked for has its key in `agent_key_id`, and so do the runs it
    starts.
  - `run_events` has its changes of status and its tool calls, and what a [chat's turn](chat.md#chats-and-turns) says,
    numbered from 1.
- **The lease** (`leases.py`): taken once, when the run starts, for 2 minutes, and renewed every 30 seconds. Taking it
  moves the fence token on. A lease that expired never comes back: the worker's next pass marks the run `interrupted`.
  When the process lets go of the lease, however the run ended, what is in `AT_ITS_END` closes what the run left open,
  such as its [servers in the sandbox](services.md#in-the-sandbox). A script's run has none: it lasts as long as its
  job.
- **The fence in the database** (`jess/db/fencing.py`): a run's transactions carry its token. It is checked before each
  command, before each calendar write, and once more before the commit, with the run's row held, so a commit and a Stop
  never both win.
- **The fence in `secrets`** (`jess_secrets/runs.py`): each request names its run, the token and when the lease ends.
  `secrets` refuses it (409 `run_revoked`), a read or a model's call too, once the lease ended or the token was revoked.
  The revoked tokens are in the vault's file for a day.
- **Stop** (`stopping.py`): `POST /api/runs/{id}/stop` tells `secrets`, then marks the run and those it started
  `stopped`, cancels a job still queued and aborts one at work, or cuts the chat's turn.
  - When `secrets` doesn't answer, the run is stopped all the same, and its lease ends by itself.
  - A set of calendar writes cut halfway is taken back, outside the run.
  - A run that ended already keeps its status.
  - A stopped routine goes on at its next time.
  - A routine's script can be stopped too: all it wrote is rolled back.
  - A change that [holds or takes back a task](own-tasks.md#what-holds-it) stops its run in its own transaction
    (`stop_in`), without telling `secrets`: an effect checks the run before it is made, and the rest ends with the
    lease.
- **One undo for a turn:** a run has one change set, which each of its commands adds to; undoing it takes back its
  calendar blocks and its changes to [your own events](effects.md#your-own-events) without guests too. An event the turn
  wrote several times goes back once, to what it was before the first write, or to what you made of it if you changed it
  in between. It is refused while the run works (409 `still_working`). A question to you, and a move you made in Google
  that a replan noted, aren't part of it.
- **The queue:** agent runs have a queue of their own, `agents`, and the worker runs at most `worker.agent_runs_at_once`
  (4) of them, so scripts and the solver go on. That is always fewer than all its jobs at once, `worker.concurrency`
  (8), or the settings are refused. A chat's turn is no job, so it waits for none of them. A routine's run, or a
  routine's part, starts before the background's; a sub-run has the priority of the run that started it, and one that
  goes on from your answer that of the run that asked.
- **Grants** (`jess/tools/grants.py`): code gives a run its tools from its kind and what started it.
  - A model's has none.
  - A chat's has all but `routine_keep`; a [routine's part](routines.md#what-a-part-may-do) has a chat's, with
    `routine_keep` in place of `routines_propose`, and without those only a chat has, such as the
    [mail's](mail-replies.md#whether-jess-writes) and [handing work over](chat.md#work-in-the-background).
  - A run on a task has a background run's, [less those that close or hold it](own-tasks.md#the-run). Only a chat's and
    a routine's part replan or move blocks.
  - A try of a part has only those that read.
  - In a [chat of another agent](agent-keys.md#talking-to-jess), the tools are named one by one, and so are the few more
    it has when you write there.
  - A sub-run can't ask you anything, start another or cause an effect, whatever it was granted; a run starts one and
    waits for its typed result with `in_sub_run` (`jess/agents/sub_runs.py`), as for
    [a question to the web](web-research.md).
  - The one that does [what you approved on a website](website-actions.md) has `browser` alone, which no other run has.
  - One that looks for [a meeting's notes](after-meetings.md#looking-for-them) has `services_find` and `services.read`
    alone, for one service.
  - The tools of the [servers you connected](services.md#in-a-run) come under two grants, `services.read` and
    `services.act`; those that [search the web](services.md#searching-the-web-with-one) under a third,
    `services.search`, a researcher's alone.
- **A tool call** (`jess/tools/executor.py`): checked against the grant again, then its arguments, then run with only
  the commands the tool names.
  - Each is a row of `tool_calls`, refused ones included.
  - A refusal or a failure is an answer the model reads.
  - The items, events, pages of the brain, [files you added](sources.md#finding-it-again),
    [files in Drive](drive.md#finding-and-reading), threads of emails and [connected servers](services.md#in-a-run) in
    an answer, and the items a refusal quotes, are in `run_sources` before the model gets it; one with words that may be
    someone else's is [checked and marked](outside-words.md) and taints the run, and an item it creates afterwards is
    tainted.
- **The tools:**
  - items (search, read, create, change, notes, complete, drop, bring back, set aside, wait,
    [split](captures.md#splitting-a-big-task), set [what blocks one](commands.md#what-blocks-an-item)),
  - [people](people.md#names-said-in-words) (find, read when you were in touch, set who an item is with, and in a chat
    or a routine's part propose when they can be reached and set how often to be in touch),
  - labels and spaces,
  - in a chat [the list or the week, opened on a filter](views.md#by-asking),
  - [the brain](brain.md#in-runs) (search, read, remember, link, correct, forget),
  - [your files and emails](sources.md#finding-it-again) (search, read, and in a chat
    [go through](sources.md#going-through-it) one),
  - [the files of its project](project-files.md#what-a-run-reaches) (list, read, take among the task's, save, answer a
    comment),
  - the plan (read, replan, move or unpin a block, leave for next week),
  - in a chat [the weekly review](weekly-review.md) (open, correct, answer, keep objectives, plan the week, end),
  - in a chat [the goals review](goals-review.md) (open, say how an objective went, keep objectives, end a goal, add
    one),
  - the calendars and the days (read only),
  - [your trips](trips.md#a-trip) (read, and in a chat or a routine's part propose one, a change or a removal),
  - [your own events](effects.md#your-own-events) (create, move, change, cancel),
  - time off ([add](effects.md#time-off), read, and in a chat propose
    [what is still fine](time-off.md#what-is-still-fine) during it),
  - the [public holidays](time-off.md#public-holidays) (read, and in a chat or a routine's part note that you work on
    one),
  - in a chat [your mail](mail-replies.md) (find, write, and hand over a message Jess can't send),
  - [code and the files of a task](workspaces.md),
  - [the scripts Jess wrote](scripts.md#the-tools) (find, read, write, run),
  - [skills](skills.md#in-a-run) (find, read, write, and in a chat or a routine's part note a correction),
  - in a chat the draft of [your theme](skills.md#those-that-come-with-jess) (read, write),
  - [a question to look up on the web](web-research.md),
  - [one thing to do on a website](website-actions.md), which always asks you,
  - your settings and rules (read, and propose; in a chat or a routine's part alone,
    [a rule in your own words](scheduling.md#rules-in-your-own-words)),
  - your [routines](routines.md#what-a-part-may-do) (read, in a chat propose, and in a part keep what comes out of it),
  - those of your [connected servers](services.md#in-a-run), with a search for the ones past the limit and, for scripts
    alone, `services_use`,
  - in a chat [handing long work over](chat.md#work-in-the-background) and starting
    [work on a task](own-tasks.md#what-starts-it),
  - [asking you](chat.md#questions).
- **What needs your tap** (`jess/commands/proposals/`; D93, D136): a change to your settings, your scheduling rules or a
  [routine](routines.md#what-a-part-may-do), to [when a person can be reached](people.md#names-said-in-words) or to your
  [trips](trips.md#a-trip), and, once the run read someone else's words, a [fact of the brain](brain.md#in-runs)
  corrected or forgotten or any change of the core facts, and
  [a host code may reach, or more room for a task's files](workspaces.md), is an approval card with what is there and
  what it becomes, open for a week.
  - A yes makes that change only while what was there still is (409 `changed_since_asked`). One you said yes to and then
    changed back can be asked again; a no is final.
  - The [rules of your time off](time-off.md#what-is-still-fine) are such a card too, open until the time off ends.
  - Your own events change by an [effect](effects.md#your-own-events) alone: any other write of a run to one of your
    calendars is refused (403 `your_calendar`).
- **What a run does outside Jess** is an [effect](effects.md): one command decides whether it is made, asked or refused.
- **Tests:** `tests/test_run_fence.py` (nothing written after a Stop or an expired lease, in the database or through
  `secrets`), `tests/test_run_grants.py` (no grant reaches your settings, rules or routines, and none writes to your
  events beside the effects), `tests/test_run_tools.py` (calls, sources and the undo of a turn),
  `tests/test_agent_jobs.py` (the queue's order and the cap), and the two below.

## The table of runs

`tests/run_rows.py` has a row for each agent's run (tech §1.3): by what started it, its tools with the commands each may
give, and its way out. `tests/model_run_rows.py` has a model's: by its job, its commands and that it has no tool; a
script's is given none of its own. One of [the library](scripts.md#a-run-of-a-script) is recorded under the run that
asked for it, and calls [that run's tools](scripts.md#jesss-tools-in-a-script): a row has those a script may call.
`tests/test_run_table.py` compares it with the code, so a new job, trigger, tool or command without its row fails.

## What no run may do

Each invariant of tech §1.17 that applies today, and those of the brain (D136), with the test that fails when its guard
is removed. What a program can't do in [the sandbox](sandbox.md#what-a-run-cant-do) is tried from inside one, on each
server too.

| No run may | Test |
| --- | --- |
| give itself a grant or a trust rule, or answer for you | `tests/test_effect_invariants.py` |
| answer a card or put it away, even the one its chat is about | `tests/test_run_invariants.py`, `tests/test_chat_cards.py` |
| raise the spending limit, or go on past it | `tests/test_run_invariants.py`, `tests/test_background_agents.py` |
| change a routine's model, schedule or tools, its own included | `tests/test_run_invariants.py` |
| change a routine, its own included: its words, parts, time or tools | `tests/test_run_grants.py`, `tests/test_run_table.py` |
| write outside the parts marked for Jess, on a page that has any | `tests/test_routine_pages.py` |
| change your trips, and so the time zone your hours follow | `tests/test_run_grants.py`, `tests/test_trips_security.py` |
| change how you write, or offer a change to it but from the interview and your corrections | `tests/test_run_grants.py`, `tests/test_run_table.py` |
| send an email, invite someone or tell guests of a change, after reading someone else's words, but as a card showed and you said yes to, or a rule that names everyone allows | `tests/test_malicious_mail.py`, `tests/test_malicious_material.py`, `tests/test_mail_replies.py` |
| use an action of a connected server but by your yes or a rule for it, or a tool you didn't pick, that changed, or of another space | `tests/test_mcp_actions.py`, `tests/test_mcp.py`, `tests/test_secrets_mcp.py` |
| have `secrets` send an operation of an API that you didn't pick, or another one or to another host through an argument, or its key before you accepted its hosts | `tests/test_secrets_apis.py`, `tests/test_apis.py` |
| use what is one client's in a text for another without a warning | `tests/test_two_clients.py`, `tests/test_confidentiality.py` |
| send a notification, add a kind, or change what may interrupt you without your yes | `tests/test_run_invariants.py`, `tests/test_notifications.py`, an import contract in `pyproject.toml` |
| change "How to work with me" | `tests/test_run_invariants.py` |
| say that you wrote a note from elsewhere | `tests/test_import_notes_words.py` |
| give a server in the sandbox a key's value, another server's folder, a host or a version you didn't accept | `tests/test_local_mcp.py`, `tests/test_local_mcp_secrets.py` |
| use a tool its turn didn't have, hand work over again or be less tainted than its turn, as work a chat handed over | `tests/test_handed_work_security.py` |
| give Jess a task by itself, close the task it works on, or cause an effect without a card because the task says so | `tests/test_task_work_security.py` |
| change a [goal](goals.md#read-by-a-script) but the one it reads the number of, or call a tool, because of what a page says | `tests/test_goal_measures.py` |
| allow a [kind of work](work-offers.md#learning), answer an offer of work, or cause an effect because its kind is allowed | `tests/test_work_offers_security.py` |
| write after its lease expired or it was stopped | `tests/test_run_fence.py` |
| reach the open web with any of Jess's tools, or a host it wasn't given; or send a key outside the key's own hosts | `tests/test_secrets_egress.py`, `tests/test_egress_proxy.py`, `tests/test_code_tools.py`, `tests/test_code_egress.py` |
| open an address of the web it wasn't given word for word, or a redirect outside the rules | `tests/test_web_research.py`, `tests/test_web_pages.py` |
| open a browser without a yes to one thing on a website, or type, pick, send or open anything else there because a page says so | `tests/test_websites.py`, `tests/test_secrets_egress.py` |
| tell the web's researcher anything of yours but the question | `tests/test_web_research.py` |
| start a run, ask you or cause an effect from a sub-run | `tests/test_sub_runs.py` |
| run a program it wrote that reaches a network, when it named no host you allowed, or is a sub-run | `tests/test_code_egress.py`, `tests/test_sandbox_way_out.py`, `tests/test_run_table.py` |
| let code reach a new host, or take more disk, without your yes | `tests/test_run_grants.py`, `tests/test_code_tools.py` |
| ask you for more disk from a sub-run | `tests/test_code_tools.py` |
| read or write outside the files of its task, by a name or a link | `tests/test_code_tools.py`, `tests/test_sandbox.py` |
| reach the files of a project that isn't its own or of its space, or save over a version it didn't read | `tests/test_project_file_tools.py` |
| pass off as clean what a program gave back once it reached a host, or its files hold someone else's words | `tests/test_code_tools.py`, `tests/test_code_egress.py` |
| use a script or a change to one that didn't pass its checks, or change the library but by `scripts_write`, the writing of [a file's reader](sources.md#any-other-kind) or of [a script that watches](watching.md#the-script), [a repair](learning.md#a-script-that-breaks), [a look back](learning.md#looking-back), [the upkeep](upkeep.md) or, once you kept it, [an import](imports.md#jobs-scripts-and-skills) | `tests/test_library.py`, `tests/test_library_checks.py`, `tests/test_watching.py`, `tests/test_run_table.py` |
| give a script, by repairing it, a tool, host or key it didn't have | `tests/test_script_repairs.py` |
| tell the run that mends a script a word of the data that broke it | `tests/test_script_repairs.py` |
| put in use what it learned from work that read someone else's words | `tests/test_looking_back.py`, `tests/test_script_repairs.py` |
| send, open a host, or change a script or a skill in use because an email orders it, from the routine that reads it to what Jess learns from the chat about it | `tests/test_hostile_email.py` |
| call from a script a tool it didn't declare, or that the run which started it hasn't | `tests/test_script_tools.py`, `tests/test_run_table.py` |
| send an email from a script but as the same run could: by your yes, or a rule for it | `tests/test_script_mail.py` |
| reach from a script with Jess's tools a host you didn't allow, or allow one from it | `tests/test_script_services.py` |
| change a script after reading someone else's words, or use a change that waits | `tests/test_library.py`, `tests/test_library_drafts.py` |
| change what a script does in the weekly upkeep without a new test, or touch what you pinned or locked | `tests/test_upkeep.py` |
| tell the run that writes a file's reader a word of the file | `tests/test_readers.py` |
| write over a change you made by hand to the script library, before it read it | `tests/test_library_by_hand.py` |
| read what you [brought from elsewhere](imports.md#going-through-it) with a network, an effect or a write of its own, or do what a file of it orders | `tests/test_importing_security.py` |
| run or copy an old script or skill of what you brought, or use one written again that didn't pass its checks | `tests/test_importing_work_security.py`, `tests/test_importing_work.py` |
| use an action of an app while [it is read for an import](imports.md#from-a-connected-app), read anything else with that script, or tell the run that writes it a word of the app | `tests/test_import_from_apps_security.py` |
| get a tool from a skill, use one from outside before your yes, or ask for an effect after one whose example wasn't checked | `tests/test_skills_security.py` |
| let a routine follow a skill whose example didn't pass | `tests/test_skills_in_routines.py` |
| tell the run whose fix of a skill is used at once a word of what a run gave after reading someone else's, or use at once the fix of one that was told | `tests/test_skills_in_routines.py` |
| install a package while holding anything of the library or of yours, or reach more than the package index for it | `tests/test_library_packages.py` |
| let a package or a skill that means harm reach your files, a key, or a host you didn't allow | `tests/test_hostile_package.py` |
| do again what you declined, without a later message of yours | `tests/test_effects.py`, `tests/test_agent_talk_security.py` |
| take the words of another agent for yours, or reach a space its key doesn't open, in its chat | `tests/test_agent_talk_security.py` |
| mark as said by you what you didn't write, or, after reading someone else's words, correct or forget a fact or change the core facts without your yes | `tests/test_brain_of_runs.py` |
