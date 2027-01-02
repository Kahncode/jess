# The script library

The code Jess writes for you, kept in one Python project where nothing is used before it passed its checks (M12).

- The target: [tech §4.6](../spec/technical/04-ai.md), [features §17](../spec/features/06-brain-and-skills.md),
  [D22](../spec/decisions/d001-d050.md),
  [D161, D163, D166, D167, D170, D171, D187, D198](../spec/decisions/d151-d200.md).
- How a script is written: [the guide](../guides/scripts.md).
- `jess/library/`, `jess/commands/library/`, `jess/tools/scripts.py`, `scripts_writing.py`, `scripts_running.py`,
  `script_calls.py`, `in_scripts.py` and `deciding.py`; `jess/api/library_*.py`; migrations 0095, 0109 and 0123; tables
  `library_files`, `library_checks`, `library_reads`, `library_drafts`, `library_draft_files` and `library_changes`.

| Where | What |
| --- | --- |
| [jess/library/](../../jess/library/__init__.py) | what works on the files alone: who uses what, what a script declares, the checks, the packages. It writes nothing in the data repository, and runs no code of the library in Jess's own process |
| [jess/library/programs/](../../jess/library/programs/__init__.py) | what runs in the sandbox for it |
| [jess/library/seed/](../../jess/library/seed/pyproject.toml) | what a new instance starts with: three shared modules, and the script `export_prompt`, the message that asks another assistant for [all it holds](imports.md) |
| [jess/commands/library/](../../jess/commands/library/__init__.py) | the files with the rows that record them, a change with its checks, and the changes that wait |

## The version in use

- **Each file has two versions** in `library_files`, by the ids git gives their contents: the one in use, and the one in
  the folder. They differ only after a change by hand that isn't in use.
- **Nothing is in use that didn't pass.** `library_checks` has each whole version of the library that was checked, by a
  hash of all its files. The function that writes the files refuses any other (`not_checked`), whoever calls it.
- **A change is one commit,** `script: …`, with its rows, in the change set of the turn that made it.
  [Readers of files](sources.md#any-other-kind) are written by a run of their own. A transaction that fails takes the
  files back.
- **It starts at its first use,** with the seed. Files that were there already stay, as changes of yours.

## Changes by hand

You may edit the files on the server. At the next use of the library, the change is committed and recorded as yours
(`script: outside edit`), then checked as it is, never reformatted. The nightly backup commits it too, without checking
it.

- **It passes:** it is in use from then on.
- **It doesn't:** your file stays as you left it, the last good version goes on running, and `scripts_find` and
  `scripts_read` say why. Mended, it is checked again, and so it is once anything else in the version in use changes,
  such as the module it lacked.
- **Several at once** are checked together, then, should they fail, each module by itself with its tests. One that fails
  doesn't hold up the others.

## The checks

`checks.py`, in [the sandbox](sandbox.md), without network, in two runs:

1. **Format, lint and types,** of the whole library. No code of the library runs here, so none can speak for the result.
   What Jess writes is formatted first, and what the lint can mend is mended.
2. **The tests** of what changed and of all that uses it, found from the imports (`graph.py`). They also give what each
   script takes and gives, as JSON Schemas.

Before either, code reads the shape of each module without running it (`described.py`): its docstring, `Given`, `Answer`
and `run`, its tests' file, what it declares and what it imports, and, of a
[planning rule](scheduling.md#rules-in-your-own-words) or [a script that watches](watching.md#the-script), what it may
not use (`ruling.py`). The tools are in the sandbox's image, from the seed's lock.

## Packages

Any package of the public Python index, without asking (D163). `installing.py`, `at_the_index.py` (the run that reaches
the index) and `published.py` in `jess/commands/library/`, `packages.py` in `jess/commands/workspaces/`.

- **From what the modules declare,** code writes `dependencies`, and a run locks them with their hashes.
- **A run of its own** looks them up, and another installs them. Each holds the project's two files alone, has no tool
  and no key, and reaches `pypi.org` and `files.pythonhosted.org` through [the proxy](egress.md), nothing else.
- **Ready-made packages only,** wheels (D187): no code of a package runs while it is looked up or installed. One that
  must be built is refused.
- **What is refused,** by Jess and not by the run (`published.py`): a package from elsewhere, a file without a hash or
  whose hash isn't the index's, a version published in the last 7 days, one with a known vulnerability, as the index
  itself lists them, and one the index says nothing of. The packages a package needs are held to the same.
- **Where they are:** one read-only file for each lock, in `workspaces/library-packages/`, with those of
  [the MCP servers in the sandbox](services.md#in-the-sandbox). A run gets a copy, which never comes back. No backup has
  them: they are installed again from the lock when they are missing. One unused for 14 days goes with
  [the nightly tidying](workspaces.md#the-files-of-a-task).

A library that needs nothing but Pydantic installs nothing: the image has it.

## The tools

| Tool | Does | Not given to |
| --- | --- | --- |
| `scripts_find` | the scripts, and the functions of the shared modules, by words: what they are named, do, take and give, and the routines with a part that runs each | a try of a routine's part |
| `scripts_read` | files whole, by name or path, with their tests, what they use and what uses them; the last versions; a file as a past version had it; or how a script calls one of [Jess's tools](#jesss-tools-in-a-script), by the tool's name, or what a [planning rule](scheduling.md#rules-in-your-own-words) takes and gives, by `library/planning.py`, or [a script that watches](watching.md#the-script), by `library/watching.py` | a try |
| `scripts_write` | writes or removes up to 20 files as one change, checked, or changes nothing | a try, a sub-run |
| `scripts_run` | runs a script on what it is given | a try |

- **Read before write:** a file the run hasn't read as it is now is refused (`read_first`), in use or changed by hand,
  also when you save it while the checks run. `library_reads` has what each run read: the version in use, and the one in
  the folder. A script that needs a package is refused (`changed_by_hand`) while your own change to `pyproject.toml` or
  `uv.lock` isn't in use.
- **Near ones:** a new script is answered with up to three that share the most words with it.
- **The index:** the scripts by name with what each does are in the [stable part](chat.md) of a chat's context and of a
  background agent's, in about 4,000 characters. When there are more, those you pinned are in it first, then those that
  ran the most. A chat keeps its own until it is compacted. The scripts that [watch](watching.md#the-script) are in
  neither the index nor what `scripts_find` and `scripts_read` give.
- **One space:** a script may be limited to one (`space_id`), with no change to its text too. It is then listed, and
  runs (`other_space` otherwise), only for a run about an item of that space, or a chat linked to one.

## A run of a script

The version in use runs in the sandbox, in the folder of [the task's files](workspaces.md), without network unless it
[declares hosts](#services). The library goes beside them, under `.library/`, and never comes back into them. What it
leaves there is kept only when it went to its end: one that broke starts again from the files as they were. What the
script answers is someone else's words in the same cases as [any program's](workspaces.md#whose-words).

Each is a row of `runs` once it ended, of kind `script`, with its name (`script`), the version of its file
(`script_version`), its result, and what it gave or why it failed. Its parent is the run that asked, or the one that
reads the file for [a reader](sources.md#any-other-kind). The script that
[reads an app for an import](imports.md#from-a-connected-app) has no row of its own: the run that starts it is its
record. "Ran 214 times, failed twice" is a query on them, and `scripts_find` gives both. A script given something else
than what it takes didn't run, and has no row.

## Jess's tools in a script

`script_calls.py`. A script declares the tools it uses, and calls them by the functions of `library/jess.py`.

- **`library/jess.py`** is generated from the tools' own types ([toolbox.py](../../jess/library/toolbox.py)), always
  this release's, and is no file of the library: it goes beside it in each check and each run, when a module names it.
  So pyright checks scripts against it. What runs it is [programs/toolbox.py](../../jess/library/programs/toolbox.py).
- **The way back:** each call is a line of JSON on the connection Jess opened to run the program. The script holds no
  address, token or credential of Jess.
- **The same executor:** a call goes through [the one of the run that started it](runs.md), with its grants, fence,
  trust ladder and change set, and is recorded in `tool_calls`. So undoing the turn takes back what its scripts changed
  in Jess, and an email raises [the card a chat's does](mail-replies.md).
- **What it may call:** what it declares (`not_declared`), and the run that started it has (`not_granted`).
  - `in_scripts.py` leaves out the tools that run programs or work on the task's files, those that take or save
    [a project's files](project-files.md#what-a-run-reaches), those of
    [the web](web-research.md), the one that [hands work over](chat.md#work-in-the-background), the one that starts
    [work on a task](own-tasks.md#what-starts-it), those of [skills](skills.md) and of the theme's draft, the one that
    proposes a planning rule in your own words, the one that [opens a view](views.md#by-asking),
    those of [the automatic reply](effects.md#the-automatic-reply),
    those of [websites](website-actions.md),
    [`tell_me_when`](watching.md#asking) and [`goals_measure`](goals.md#in-chats-and-the-api).
  - `services_use`, a tool of [a service you connected](services.md#an-api), is for scripts alone.
  - [The table of runs](runs.md#the-table-of-runs) has a row of the others.
- **Other people's words:** a script that reads some taints its run, and what the run creates is marked so. One that has
  a way out, or whose task's files hold such words, taints it before its first call, as nobody can tell what it writes
  in Jess from what it reads there. The script itself gets the words without their marks; what it gives back is marked
  for the model.
- **`jess.decide`** (`deciding.py`) is one typed answer of the `classifier` model, or of `research` when `careful`. The
  question must be written out in the script's code (`texts_in`), and what it is about is
  [checked and marked](outside-words.md) once the run read someone else's words. It is metered as the run's, and stops
  at the spending limit, in a chat too.

**A question** (`ask_user`) ends the program, so a script that waits holds no place in the sandbox.

- The run then waits [as for any question](chat.md#questions), with the journal of what the script had done: each call
  and its answer. After your answer the script starts again from the beginning, and each call that is in the journal
  gets its answer from there, without being done.
- In a chat, the journal is kept with the turn's run too (`jess/chat/scripts_asked.py`): when the turn is cut with its
  process, the turn your answer starts goes on with the script first, and the model reads what it gave. One that asks
  for something else than the journal has is stopped (`WentAnotherWayError`).
- A question after the script reached a service, outside `jess.once`, is refused (`ask_first`).
- A `once` that failed after it reached one counts as outside, as nobody can tell what it sent.
- Scripts that may ask take turns, and none starts while another of its run waits for your answer (`one_at_a_time`). It
  has its row in `runs` once it ended, one in all: failed, when it may no longer go on, as with a host you took back
  meanwhile.

## What you change and decide

`/api/library/scripts` ([library_scripts.py](../../jess/api/library_scripts.py)), yours alone: no run may call these
commands. Each answers with the whole page and can be undone.

- **The list:** each script says what it `takes`, as JSON Schema (none until one passed its checks), from which
  [a routine's page](web-brain.md#a-routines-page) makes the form of a part.
- **The page:** `GET /{name}` has what it does, its code and tests, how often it ran and failed, its versions, and the
  routines, scripts, skills and planning rules that use it.
- **Its code and tests:** `PUT /{name}` answers once the checks ran. One that fails is kept in the folder, as a change
  by hand is, and the page has it as `edit` with what the checks said; the last version that passed goes on. A save
  names the version it started from (409 `changed_meanwhile`).
- **An earlier version:** `POST /{name}/go-back` is checked with the library as it is now. If it fails, nothing changes
  (`checks_failed`).
- **Pinned** puts it first in the index. **Locked:** only you change it, not a run nor a draft (`locked`). **For one
  space:** as for one written there.

## Services

`jess/commands/library/services.py`, `jess/tools/ways_out.py`. The way out is [the proxy's](egress.md), opened for one
run of the script.

- **With any of Jess's tools,** a script reaches only the hosts it declares, and only if you allowed each. **Without,**
  it reaches any public address it declares, or any at all with `"*"`, and gets none of the task's files. A run that
  read someone else's words can't start one with `"*"`.
- **The card,** the only one: "A service a script wants" (`proposals.code_host`), once for each host you haven't
  allowed, for all scripts. Code writes it: the host, the script, what its tools read, and its key. It is raised when
  the script is kept, by `scripts_write`, by using a draft or after a change by hand, and when it is run and has none.
- **Until your yes** the script is kept but not in use: `scripts_run` refuses it (`waits_for_host`), and `scripts_find`
  says what it waits for. This is worked out from what scripts declare and what you allow now, so nothing has to be put
  back in use. Saving a key for the host is a yes too. A no is final.
- **The list:** `GET /api/library/services`, each host with when it was allowed, the key that keeps it, and the scripts
  that would stop.
- **Taking one back:** `POST /api/library/services/take-back` answers with the scripts that stop. It is yours alone. A
  host that a saved key is for is refused (409 `key_for_host`): delete the key. Undo allows it again.
- **A sub-run** starts no script that declares hosts.

## Kept in order

[The upkeep](upkeep.md) merges duplicates, takes newer packages and mends what fails, each week. It leaves alone what
you [pinned or locked](#what-you-change-and-decide).

A script that breaks is mended, and what is repeated is offered to be kept: [learning](learning.md). One that watches is
mended [in its own way](watching.md#what-is-never-news).

## Changes that wait

`drafts.py`, `using_drafts.py`. A change is a draft, and nothing in use moves, when its run had read someone else's
words: `scripts_write` then checks it all the same, and asks what would be different in plain words, with an example of
before and after. The command that keeps a change refuses such a run too. An update of a skill that
[changed the same lines as you](skills.md#those-that-come-with-jess) is the other draft. One kind of script is used at
once all the same: [one that watches](watching.md#the-script), kept by a command of its own (D199).

- **A draft holds** why, what would be different, the example, whether it came from outside words, and what each file
  would hold with the version it was made on. Its files are in its rows, never in `skills/`. [Skills](skills.md) have
  the same drafts.
- **In plain words:** what a draft says to you is refused if it has code in it (`jess/library/plain.py`), so no question
  shows any. What code writes of a release leaves such lines out.
- **Using one is yours alone:** no run may. It is put on the version in use now, checked again, then written. When a
  file changed since, code puts the two together. Where both changed the same lines, it is refused (`draft_outdated`)
  and goes on waiting. A skill has no code to check: it is held to [its limits](skills.md#a-skill) again.
- **From an import,** your yes was given on [its card](imports.md#jobs-scripts-and-skills), so code uses the draft by
  itself once it passed, and it has no card in the Inbox.
- **The API:** `GET /api/library/drafts`, `POST /api/library/drafts/{id}/use`, which answers once the checks ran, and
  `POST /api/library/drafts/{id}/drop`. The [Brain](web-brain.md#skills-and-scripts) shows each on its page, and
  Settings lists them.
- **One card each in the Inbox** (`waiting.py`, kind `library.change`), which never notifies: what would be different,
  Use it, Drop it. It follows the drafts in the same transaction, so what is answered anywhere is answered everywhere,
  and Undo brings the card back. It can't be answered as a decision (409 `standing_decision`): using a draft runs its
  checks.

## What Jess changed by itself

`own_changes.py`, table `library_changes`. Each fix of a skill, lesson, release put together with yours, draft you used,
and weekly change of what a script does or a skill asks for is noted in the change set that made it: why, what is
different, before and after, in plain words, without code. So Undo takes the note away too.

- **Activity** has them on its entry (`own_changes`), also once it was undone.
- **The page** of a skill or a script has the last one (`last_change`), with its Undo: whether it can still be undone,
  and whether that takes back other changes made with it, as the upkeep's.

## Undo, past versions and restore

- **Undo** of a turn takes back its scripts with all else it did, in one more commit. It is refused when something in
  use depends since on what it would take back. When what it leaves never passed as a whole, everything is checked
  before the next run.
- **An older version** is read with `scripts_read`, and put back by writing it again, or by you from
  [its page](#what-you-change-and-decide), checked like any change.
- **Going back to a time, and a restore,** bring the files with the data repository and the rows with the database. The
  packages are installed again at the next use. A version that no commit holds is no longer in use, and the file in the
  folder is checked instead.

## Tests

- `tests/test_library.py`: the tools end to end. A script written on the shared helper by a recorded model, run, and
  undone with its turn, with the real checks; and with a stand-in for them, what fails, drafts from outside words, one
  space, files older than the database, and that no other tool writes the library.
- `tests/test_library_by_hand.py`: changes by hand, with the stand-in: used, kept out of use, checked again, and never
  written over unseen.
- `tests/test_library_checks.py`: the real checks, on the seed and on a library that fails each of them.
- `tests/test_library_packages.py`: an invented index. What is refused, and what the installing run holds and reaches,
  [with the real proxy](egress.md#tests) too.
- `tests/test_hostile_package.py`: a package that means harm, installed, checked and run in a script,
  [with the real proxy](egress.md#tests): it gets the script's own host, placeholder key and tools, and nothing more.
- `tests/test_library_needs.py`: what a module may declare as a package, and the locks that are refused.
- `tests/test_script_tools.py`: the tools in a script, what is refused, the taint, a question in a chat, also in a turn
  that is cut, and undo, with the real checks once. `tests/test_script_questions.py`: a question that ends a job's run,
  and `jess.decide`. `tests/test_script_services.py`: the card, waiting, a no, a key, and taking back.
  `tests/test_script_mail.py`: an email from a script waits on the card a chat gets.
- `tests/test_brain_scripts.py`: the page, a change saved with an error, going back, pinned, locked and for one space,
  and that no run may.
- `tests/test_library_restored.py`: going back to a time and a restore, with a real dump of the database: the scripts, a
  draft still to be used, and the services allowed then.
- `tests/test_library_drafts.py`: drafts used, merged, refused and undone, each with its card.
- CI's `stack` job runs the checks on the seed in the real container.
