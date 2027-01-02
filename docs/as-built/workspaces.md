# Code and files

What a run does with code (M11b): it writes a program, runs it in [the sandbox](sandbox.md) on the files of its task,
and finds those files again the next time. The target: [tech §1.4, §1.7, §4.1](../spec/technical/01-backbone.md),
[D167, D174](../spec/decisions/d151-d200.md). `jess/commands/workspaces/`, `jess/tools/`; migration 0092; tables
`workspaces`, `workspace_rooms`, `code_hosts` and `kept_files`.

## The files of a task

Those a project keeps are [apart](project-files.md).

- **Whose they are** (`kept.py`): those of the item the run is about, or of the oldest open item linked to its chat, for
  a turn or [work it handed over](chat.md#work-in-the-background). A chat about none has its own, which go to its task
  once it has one, so its next turn and the task's next run find them. When that task has files already, the chat goes
  on with its own. A run about none has its own too, which a run that goes on from your answer finds again. No run can
  name another's.
- **Where:** a folder of `workspaces/` named by an id, which the API and the worker mount, and no other container.
  Nothing backs it up, and no undo covers it.
- **There and back:** the files go to the sandbox with each program, and only what it changed comes back. So two runs of
  a task can work at once; of a file both change, the last one stays. What a program changed goes back where it was
  opened, whatever the chat became about meanwhile. A program stopped by a limit changes nothing, nor does
  [a script of the library](scripts.md#a-run-of-a-script) that fails.
- **Nothing leads outside** (`folder.py`, `jess/sandbox/files.py`): a name with `..`, an absolute one, a link, a device
  or a pipe is refused both ways, and the run is told which.
- **Room** (`room.py`): 64 MB for a task and 2 GB in all (`workspaces.max_mb`, `workspaces.max_total_mb` in the
  settings). Past the first, nothing is kept; past the second, a new task gets no files. Either way Jess asks you for
  twice as much, on a card; a sub-run is only refused (`no_room`), as it never asks you anything. Listing and reading
  need no room: they make no folder. A task's own never goes over 128 MB, as a run holds it in memory.
- **They go** at 04:00 UTC (`tidying.py`, the routine `workspaces.tidy`, which the worker turns on by itself): those of
  a task done or dropped, once an hour has passed since a run used them, and those no run used for 14 days. A folder
  that no row names goes too, but two: `library-packages`, which holds [the packages](scripts.md#packages) of the script
  library and of the MCP servers, each gone once unused for 14 days, and `server-folders`, which holds
  [what each MCP server keeps](services.md#in-the-sandbox) until its connection is removed. What is worth keeping is
  kept first, with `files_keep`.

## The tools

| Tool | Does | Not given to |
| --- | --- | --- |
| `code_run` | Python or a shell command, on the task's files | a try of a routine's part |
| `code_git` | git; a clone is shallow unless it says otherwise | a try |
| `files_list`, `files_read`, `files_write` | the task's files, by name | a try |
| `files_add` | puts [a file you added](sources.md) among them, by its id, once it was read and checked | a try |
| `files_keep` | keeps a file for good: it becomes a source, linked to the task (`kept_files`), read and checked as any other. One of the same content that was there is linked instead, to as many tasks as keep it | a try, a sub-run |
| `web_download` | one file, from a host you allowed | a try, a sub-run |
| `code_hosts`, `code_propose_host` | the hosts and keys code may use; asks you for one more | a try, a sub-run |

[The table of runs](runs.md#the-table-of-runs) has each, checked against the code. A program gets 2 minutes unless the
call asks for more, up to 30. The model reads the first and last 10,000 characters of what was printed. **Show work**
has the code and what it printed (`tool_calls.output`).

**A chat's code starts at once:** background programs share [half the places](sandbox.md#places) at most.

## What code may reach

- **Nothing,** unless the call names hosts in `hosts`. The program then has no network at all.
- **Hosts you allowed** (`hosts.py`): by a card, asked once for all code (`proposals.code_host`), or by giving a key
  that is for them. A yes covers [scripts](scripts.md#services) too, and one of theirs covers all code. Any other is
  refused before the program starts (`host_not_allowed`). `secrets` checks the run again, and never gives the open web
  to one with any of Jess's tools.
- **One key,** `key_id`: the program finds a placeholder in `JESS_KEY`, which [the proxy](egress.md#keys) replaces on
  the way to that key's own hosts. Every host of the call must be one of them (D174). Never a key Jess itself uses, nor
  one of a [connected server](services.md).
- **A sub-run's code reaches nothing.** It isn't given `web_download`, which is what opens the way out.
- The way out opens for one program and is renewed with the run's lease (`jess/commands/workspaces/way_out.py`). Stop
  closes it.

## Whose words

What a program gives back is someone else's words when the run had read any, when the task's files hold some, or when it
could reach a host; the run is then tainted, and the text is [checked and marked](outside-words.md). The files are
marked the same way (`workspaces.tainted`), for good. Whoever opens them is also recorded to have read what the runs
that wrote them had (`run_sources`), so the checks of what one client may see of another still hold. A file you added is
always someone else's words.

## Tests

`tests/test_code_tools.py`: a chat that sums a file you added, the files found again, names and links that lead outside,
the nightly clearing, a chat whose files go to its task, the limits and their cards, a sub-run that asks nothing, a chat
with every background place taken, and no open web. `tests/test_code_egress.py`: [with the real proxy](egress.md#tests).
