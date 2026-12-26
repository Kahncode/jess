# Runs of models and agents

What an agent's run is, whatever it does: the [chat](chat.md) has the loop that calls a [model](models.md), and the questions of a run. How to write one, or a tool: [the guide](../guides/agent-runs.md) (tech §1.4, §1.5, §1.8; `jess/commands/runs/`, `jess/tools/`; migration 0044).

- **The record:** a run of kind `model` or `agent` is a row of `runs`, with what started it (`chat`, `background`, `run` for one another run started, `answer` for one that goes on from [your answer](chat.md#questions), or a routine's wake or test-fire), its parent, the item it is about, the tools granted, whether it read untrusted content (`tainted`) and its cost in dollars. `run_events` has its changes of status and its tool calls, and what a [chat's turn](chat.md#chats-and-turns) says, numbered from 1.
- **The lease** (`leases.py`): taken once, when the run starts, for 2 minutes, and renewed every 30 seconds. Taking it moves the fence token on. A lease that expired never comes back: the worker's next pass marks the run `interrupted`. A script's run has none: it lasts as long as its job.
- **The fence in the database** (`jess/db/fencing.py`): a run's transactions carry its token. It is checked before each command, before each calendar write, and once more before the commit, with the run's row held, so a commit and a Stop never both win.
- **The fence in `secrets`** (`jess_secrets/runs.py`): each request names its run, the token and when the lease ends. `secrets` refuses it (409 `run_revoked`), a read or a model's call too, once the lease ended or the token was revoked. The revoked tokens are in the vault's file for a day.
- **Stop** (`stopping.py`): `POST /api/runs/{id}/stop` tells `secrets`, then marks the run and those it started `stopped`, cancels a job still queued and aborts one at work, or cuts the chat's turn. When `secrets` doesn't answer, the run is stopped all the same, and its lease ends by itself. A set of calendar writes cut halfway is taken back, outside the run. A run that ended already keeps its status. A stopped routine goes on at its next time. A routine's script can be stopped too: all it wrote is rolled back.
- **One undo for a turn:** a run has one change set, which each of its commands adds to; undoing it takes back its calendar blocks and its changes to [your own events](effects.md#your-own-events) without guests too. An event the turn wrote several times goes back once, to what it was before the first write, or to what you made of it if you changed it in between. It is refused while the run works (409 `still_working`). A question to you, and a move you made in Google that a replan noted, aren't part of it.
- **The queue:** agent runs have a queue of their own, `agents`, and the worker runs at most `worker.agent_runs_at_once` (4) of them, so scripts and the solver go on. That is always fewer than all its jobs at once, `worker.concurrency` (8), or the settings are refused. A chat's turn is no job, so it waits for none of them. A routine's run starts before the background's; a sub-run has the priority of the run that started it, and one that goes on from your answer that of the run that asked.
- **Grants** (`jess/tools/grants.py`): code gives a run its tools from its kind and what started it. A model's has none. A chat's has all; only it replans or moves blocks. A sub-run can't ask you anything.
- **A tool call** (`jess/tools/executor.py`): checked against the grant again, then its arguments, then run with only the commands the tool names. Each is a row of `tool_calls`, refused ones included. A refusal or a failure is an answer the model reads. The items, events and pages of the brain in an answer, and the item a refusal quotes, are in `run_sources` before the model gets it; one with words that may be someone else's is [checked and marked](outside-words.md) and taints the run, and an item it creates afterwards is tainted.
- **The tools:** items (search, read, create, change, notes, complete, drop, bring back, set aside, wait, [split](captures.md#splitting-a-big-task)), labels and spaces, [the brain](brain.md#in-runs) (search, read, remember, link, correct, forget), the plan (read, replan, move or unpin a block, leave for next week), the calendars and the days (read only), [your own events](effects.md#your-own-events) (create, move, change, cancel), your settings and rules (read, and propose), and [asking you](chat.md#questions).
- **What needs your tap** (`jess/commands/proposals/`; D93, D136): a change to your settings or scheduling rules, and, once the run read someone else's words, a [fact of the brain](brain.md#in-runs) corrected or forgotten or any change of the core facts, is an approval card with what is there and what it becomes, open for a week. A yes makes that change only while what was there still is (409 `changed_since_asked`). One you said yes to and then changed back can be asked again; a no is final. Your own events change by an [effect](effects.md#your-own-events) alone: any other write of a run to one of your calendars is refused (403 `your_calendar`).
- **What a run does outside Jess** is an [effect](effects.md): one command decides whether it is made, asked or refused.
- **Tests:** `tests/test_run_fence.py` (nothing written after a Stop or an expired lease, in the database or through `secrets`), `tests/test_run_grants.py` (no grant reaches your settings or rules, and none writes to your events beside the effects), `tests/test_run_tools.py` (calls, sources and the undo of a turn), `tests/test_agent_jobs.py` (the queue's order and the cap), and the two below.

## The table of runs

`tests/test_run_table.py` has a row for each kind of run (tech §1.3): for an agent's, by what started it, its tools with the commands each may give, and its way out; for a model's, by its job, its commands and that it has no tool; a script's is given none. It is compared with the code, so a new job, trigger, tool or command without its row fails.

## What no run may do

Each invariant of tech §1.17 that applies today, and those of the brain (D136), with the test that fails when its guard is removed. Those of the sandbox come with it (M11b).

| No run may | Test |
| --- | --- |
| give itself a grant or a trust rule, or answer for you | `tests/test_effect_invariants.py` |
| raise the spending limit, or go on past it | `tests/test_run_invariants.py`, `tests/test_background_agents.py` |
| change a routine's model, schedule or tools, its own included | `tests/test_run_invariants.py` |
| change "How to work with me" | `tests/test_run_invariants.py` |
| write after its lease expired or it was stopped | `tests/test_run_fence.py` |
| do again what you declined, without a later message of yours | `tests/test_effects.py` |
| mark as said by you what you didn't write, or, after reading someone else's words, correct or forget a fact or change the core facts without your yes | `tests/test_brain_of_runs.py` |
