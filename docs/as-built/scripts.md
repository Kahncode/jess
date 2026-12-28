# The script library

The code Jess writes for you, kept in one Python project where nothing is used before it passed its checks (M12). The target: [tech §4.6](../spec/technical/04-ai.md), [features §17](../spec/features/06-brain-and-skills.md), [D22, D163, D170, D171, D187](../spec/decisions.md). How a script is written: [the guide](../guides/scripts.md). `jess/library/`, `jess/commands/library/`, `jess/tools/scripts.py`, `scripts_writing.py` and `scripts_running.py`; migration 0093; tables `library_files`, `library_checks`, `library_reads`, `library_drafts` and `library_draft_files`.

| Where | What |
| --- | --- |
| [jess/library/](../../jess/library/__init__.py) | what works on the files alone: who uses what, what a script declares, the checks, the packages. It writes nothing in the data repository, and runs no code of the library in Jess's own process |
| [jess/library/programs/](../../jess/library/programs/__init__.py) | what runs in the sandbox for it |
| [jess/library/seed/](../../jess/library/seed/pyproject.toml) | what a new instance starts with |
| [jess/commands/library/](../../jess/commands/library/__init__.py) | the files with the rows that record them, a change with its checks, and the changes that wait |

## The version in use

- **Each file has two versions** in `library_files`, by the ids git gives their contents: the one in use, and the one in the folder. They differ only after a change by hand that isn't in use.
- **Nothing is in use that didn't pass.** `library_checks` has each whole version of the library that was checked, by a hash of all its files. The function that writes the files refuses any other (`not_checked`), whoever calls it.
- **A change is one commit,** `script: …`, with its rows, in the change set of the turn that made it. A transaction that fails takes the files back.
- **It starts at its first use,** with the seed. Files that were there already stay, as changes of yours.

## Changes by hand

You may edit the files on the server. At the next use of the library, the change is committed and recorded as yours (`script: outside edit`), then checked as it is, never reformatted. The nightly backup commits it too, without checking it.

- **It passes:** it is in use from then on.
- **It doesn't:** your file stays as you left it, the last good version goes on running, and `scripts_find` and `scripts_read` say why. Mended, it is checked again, and so it is once anything else in the version in use changes, such as the module it lacked.
- **Several at once** are checked together, then, should they fail, each module by itself with its tests. One that fails doesn't hold up the others.

## The checks

`checks.py`, in [the sandbox](sandbox.md), without network, in two runs:

1. **Format, lint and types,** of the whole library. No code of the library runs here, so none can speak for the result. What Jess writes is formatted first, and what the lint can mend is mended.
2. **The tests** of what changed and of all that uses it, found from the imports (`graph.py`). They also give what each script takes and gives, as JSON Schemas.

Before either, code reads the shape of each module without running it (`described.py`): its docstring, `Given`, `Answer` and `run`, its tests' file, what it declares and what it imports. The tools are in the sandbox's image, from the seed's lock.

## Packages

Any package of the public Python index, without asking (D163). `installing.py` and `published.py` in `jess/commands/library/`, `packages.py` in `jess/commands/workspaces/`.

- **From what the modules declare,** code writes `dependencies`, and a run locks them with their hashes.
- **A run of its own** looks them up, and another installs them. Each holds the project's two files alone, has no tool and no key, and reaches `pypi.org` and `files.pythonhosted.org` through [the proxy](egress.md), nothing else.
- **Ready-made packages only,** wheels (D187): no code of a package runs while it is looked up or installed. One that must be built is refused.
- **What is refused,** by Jess and not by the run (`published.py`): a package from elsewhere, a file without a hash or whose hash isn't the index's, a version published in the last 7 days, one with a known vulnerability, as the index itself lists them, and one the index says nothing of. The packages a package needs are held to the same.
- **Where they are:** one read-only file for each lock, in `workspaces/library-packages/`. A run gets a copy, which never comes back. No backup has them: they are installed again from the lock when they are missing. One unused for 14 days goes with [the nightly tidying](workspaces.md#the-files-of-a-task).

A library that needs nothing but Pydantic installs nothing: the image has it.

## The tools

| Tool | Does | Not given to |
| --- | --- | --- |
| `scripts_find` | the scripts, and the functions of the shared modules, by words: what they are named, do, take and give | a try of a ritual's part |
| `scripts_read` | files whole, by name or path, with their tests, what they use and what uses them; the last versions; or a file as a past version had it | a try |
| `scripts_write` | writes or removes up to 20 files as one change, checked, or changes nothing | a try, a sub-run |
| `scripts_run` | runs a script on what it is given | a try |

- **Read before write:** a file the run hasn't read as it is now is refused (`read_first`), in use or changed by hand, also when you save it while the checks run. `library_reads` has what each run read: the version in use, and the one in the folder. A script that needs a package is refused (`changed_by_hand`) while your own change to `pyproject.toml` or `uv.lock` isn't in use.
- **Near ones:** a new script is answered with up to three that share the most words with it.
- **The index:** the scripts by name with what each does are in the [stable part](chat.md) of a chat's context and of a background agent's, in about 4,000 characters. When there are more, those that ran the most are in it. A chat keeps its own until it is compacted.
- **One space:** a script may be limited to one (`space_id`), with no change to its text too. It is then listed, and runs (`other_space` otherwise), only for a run about an item of that space, or a chat linked to one.

## A run of a script

The version in use runs in the sandbox, without network, in the folder of [the task's files](workspaces.md). The library goes beside them, under `.library/`, and never comes back into them. What the script answers is someone else's words in the same cases as [any program's](workspaces.md#whose-words).

Each is a row of `runs` once it ended, of kind `script`, with its name (`script`), the version of its file (`script_version`), its result, and what it gave or why it failed. Its parent is the run that asked. "Ran 214 times, failed twice" is a query on them, and `scripts_find` gives both. A script given something else than what it takes didn't run, and has no row.

## Changes that wait

`drafts.py`, `using_drafts.py`. A change is a draft, and nothing in use moves, when its run had read someone else's words: `scripts_write` then checks it all the same, and asks what would be different in plain words, with an example of before and after. The command that keeps a change refuses such a run too.

- **A draft holds** why, what would be different, the example, whether it came from outside words, and what each file would hold with the version it was made on. Its files are in its rows, never in `skills/`. Skills have the same drafts, but none can be used yet (`skills_not_in_use`).
- **Using one is yours alone:** no run may. It is put on the version in use now, checked again, then written. When a file changed since, code puts the two together. Where both changed the same lines, it is refused (`draft_outdated`) and goes on waiting.
- **The API:** `GET /api/library/drafts`, `POST /api/library/drafts/{id}/use`, which answers once the checks ran, and `POST /api/library/drafts/{id}/drop`. No screen shows them yet.

## Undo, past versions and restore

- **Undo** of a turn takes back its scripts with all else it did, in one more commit. It is refused when something in use depends since on what it would take back. When what it leaves never passed as a whole, everything is checked before the next run.
- **An older version** is read with `scripts_read`, and put back by writing it again, checked like any change.
- **Going back to a time, and a restore,** bring the files with the data repository and the rows with the database. The packages are installed again at the next use. A version that no commit holds is no longer in use, and the file in the folder is checked instead.

## Not yet

A script can't use Jess's tools, a host or a key. Offering to keep how something was done, repairing a script that breaks, the weekly curator and the screens aren't built.

## Tests

- `tests/test_library.py`: the tools end to end. A script written on the shared helper by a recorded model, run, and undone with its turn, with the real checks; and with a stand-in for them, what fails, drafts from outside words, one space, a restore, and that no other tool writes the library.
- `tests/test_library_by_hand.py`: changes by hand, with the stand-in: used, kept out of use, checked again, and never written over unseen.
- `tests/test_library_checks.py`: the real checks, on the seed and on a library that fails each of them.
- `tests/test_library_packages.py`: an invented index. What is refused, and what the installing run holds and reaches, [with the real proxy](egress.md#tests) too.
- `tests/test_library_needs.py`: what a module may declare as a package, and the locks that are refused.
- `tests/test_library_drafts.py`: drafts used, merged, refused and undone.
- CI's `stack` job runs the checks on the seed in the real container.
