# The script library

How the code Jess writes for you is laid out and written ([tech §4.6](../spec/technical/04-ai.md), D22, D163). It is one
Python project in the data repository, apart from Jess's own code, with the same tools and the same standards. What is
built around it: [as built](../as-built/scripts.md).

## Layout

```
data/skills/
├── pyproject.toml          the project: its packages, and the settings of ruff, pyright and pytest
├── uv.lock                 every package by version and hash
├── library/                the one package
│   ├── needs.py            what a module declares that it needs
│   ├── shared/             modules that scripts are written on
│   │   ├── dates.py
│   │   └── dates_test.py   its tests, beside it
│   └── scripts/            one module for each script
│       ├── total.py
│       └── total_test.py
└── prose/<name>/           a skill: SKILL.md and example.json (as-built/skills.md)
```

- **Only `shared/` and `scripts/` are written in.** A module's name is in lower case, with digits and underscores, 60
  characters at most. `library/needs.py` and the `__init__.py` files are Jess's own.
- **`pyproject.toml`'s `dependencies` and `uv.lock` are written by code,** from what the modules declare. A package that
  no module needs any more goes.
- **A new instance starts** with three shared modules: `amounts` (reads and writes an amount in any common form),
  `dates` (reads a date in English, French or Spanish) and `tables` (CSV with any separator); and one script,
  `export_prompt`, which the skill [import](../../jess/skills/shipped/import/SKILL.md) names.

## A script

```python
"""Adds up amounts written in any common way."""

from decimal import Decimal

from pydantic import BaseModel

from library.shared.amounts import read_amount


class Given(BaseModel):
    amounts: list[str]


class Answer(BaseModel):
    total: Decimal


def run(given: Given) -> Answer:
    return Answer(total=sum((read_amount(each) for each in given.amounts), Decimal()))
```

- **`Given`, `Answer` and `run`** are what is called. Both types are Pydantic models: what goes in and what comes out
  are checked against them.
- **The docstring's first paragraph** says in plain words what it does, in 160 bytes at most: every conversation reads
  it. A shared module has one too.
- **It starts in the folder of the task's files,** which it may read and write, unless it reaches a service without any
  tool: it then gets none of them. It has no network unless it declares hosts.
- **What it needs** is said once, written out, as code reads it without running it:

```python
from library.needs import Needs

NEEDS = Needs(packages=("openpyxl>=3.1",))
```

  A package is a name, its extras and its versions, never an address or a path. A script also has the needs of the
  shared modules it stands on.

## Jess's tools

```python
import library.jess as jess
from library.needs import Needs

NEEDS = Needs(tools=("items_search", "items_create"))
...
found = jess.items_search(text="paint")
```

- **`library/jess.py` is written by code,** from the tools themselves: a function for each, with typed arguments, and a
  typed answer. pyright checks a script against it. It is no file of the library, so there is none to edit: it goes with
  each check and each run. `scripts_read` shows one tool's function by its name.
- **A tool of a connected server** has no function: `jess.call("name", {...})`, declared by its name like the others.
- **A script gets what it declares and the run that started it has,** nothing else. The tools that run programs, or work
  on the task's files, can't be called from one.
- **A refusal** is a `jess.RefusedError`, with its `code` and what Jess says of it. A script may catch it.
- **What needs a yes** answers at once, as in a chat: an email written gives the state `asked`, and the script goes on.
- **One narrow decision by a model:** `jess.decide(question, about, Answer)`. The question is a text written out in the
  script, never put together while it runs. `Answer` is a Pydantic model with 10 plain fields at most. `careful=True`
  asks the stronger model. Its cost is the run's.

### A question to the user

`jess.ask_user(card=...)` stops the script. Once answered, it **starts again from the beginning**: each call it made
before gets the answer it had, without being done again, and it goes on from the question. So it must do the same thing
each time until there:

- **Ask before you reach a service,** or reach it inside `jess.once`: what was sent there can't be taken back, and would
  be sent twice. A question after it is refused (`ask_first`).
- **`jess.once("name", do)`** keeps the first result of `do`, a function without arguments, as JSON holds it. Use it for
  a random value, or a file that is read then written.
- **`jess.now()`** is the time, and stays what it was.
- **A script that asks for something else** the second time is stopped, and says so.

One that breaks is [mended](../as-built/learning.md#a-script-that-breaks) and starts again in the same way, so all this
holds for every script, also one that asks nothing. After it reached a service outside `jess.once`, it is mended but not
run again.

## Services

```python
NEEDS = Needs(hosts=("api.ledgerly.example",), keys=("ledgerly",))
```

- **`hosts`** are those it reaches over HTTPS, by name. With any of Jess's tools, each must be one the user allowed;
  without, any public address, and `hosts=("*",)` says it can't know which.
- **A host the user didn't allow yet** is asked for once, for all scripts, when the script is kept. Until then it is
  kept, tested and not in use.
- **`keys`** has the name of one saved key at most, which must be for every host named. The script finds a placeholder
  in `JESS_KEY`, never the key, and it goes to that key's own hosts alone. A script for the keys of two services is two
  scripts.

## A script that watches

What "Tell me when" looks with is a script on `library.watching`, which Jess puts beside it. Jess writes it, in a run of
its own, and conversations don't see it ([how it is built](../as-built/watching.md)). It gets a text and says whether it
recognised it, the part that matters, and whether it happened. It is as pure as a planning rule: no tool, network, clock
or shared module.

## A planning rule

A rule for planning in the user's own words is a script too, on `library.planning`, which Jess puts beside it. It says
of one task, on the days planned, at which local times it is `allowed`, `refused` or `penalised` (rather not). Nothing
given: it says nothing of it.

```python
"""No calls on Friday afternoons."""

from datetime import time

from library.planning import Times, Week, between


class Given(Week):
    pass


class Answer(Times):
    pass


def run(given: Given) -> Answer:
    if given.task.mode != "call":
        return Answer()
    fridays = [day for day in given.days if day.weekday() == 4]
    return Answer(refused=[between(day, time(12), time(0)) for day in fridays])
```

- **The same input gets the same answer.** It has no tool, shared module, network, clock or chance. The checks refuse an
  import beyond `library.planning`, Pydantic and a short list of the standard library, and any use of the clock (`now`,
  `today`), `open`, `getattr`, `eval` or a name that starts with `__` (`jess/library/ruling.py`).
- **It has 10 seconds and 256 MB** for all the tasks it is asked about.
- **It is followed only once the user said yes** on its card, and at that version, or as
  [Jess mended it](../as-built/learning.md#a-script-that-breaks).

## A reader of files

A script named `reader_of_<start>__<ending>` reads every file of that kind you add
([as built](../as-built/sources.md#any-other-kind)). It takes `file`, a path, and gives `parts`, each with its `place`
and `text`. It may need packages, and nothing else. Jess writes them by the prompt
[write-reader.md](../../jess/agents/prompts/write-reader.md), and never changes one by itself.

## A script that reads an app

A script named `import_of_<service>_<8 hex digits>` reads an app the user connected, for an import
([as built](../as-built/imports.md#from-a-connected-app)). It declares `import_app_read` and `import_app_keep`, with
`import_app_where` and `import_app_save` when it needs them, and nothing else: no other tool, package, host or key. Only
the run that reads the app has these tools, so it works nowhere else. Jess writes it by the prompt
[write-importer.md](../../jess/agents/prompts/write-importer.md), which says what it must do, and mends it when it is
wrong.

## In tests

A test has no network, and nothing answers the tools. Give stand-ins, with pytest's `monkeypatch`:

```python
def test_it_adds_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("library.jess.items_create", lambda **given: ...)
```

## Rules

- **A script imports `library.shared` and never another script.** What two scripts need goes in `library/shared/`.
- **Every script and every shared module has its tests,** in `<name>_test.py` beside it, as functions or in classes. A
  file where no test passes, a skipped test, and one expected to fail all count as failures.
- **Format, lint and types** are held to the project's own `pyproject.toml`: ruff with nearly every rule, and pyright.
- **A change runs the tests of all that uses it.** One to a shared module runs those of every script on it. One to
  `pyproject.toml` or `uv.lock` runs all.

## Changing what a new instance starts with

It is [jess/library/seed/](../../jess/library/seed/pyproject.toml), a project of its own: ruff takes its settings, and
Jess's pyright and pytest leave it out.

- **Check it:** `uv run pytest tests/test_library_checks.py -n 0` runs the library's own checks on it.
- **Lock it again,** after changing its `pyproject.toml`: `uv lock --project jess/library/seed`. It takes no version
  under 7 days old.
- **Its lock also makes the sandbox's image:** ruff, pyright, pytest and Pydantic are installed there from it, by hash.
  Dependabot proposes newer ones.
- **It reaches new instances only.** One that has a library keeps its own, so a skill that names a script of it also
  says what to do without.

## Changing a skill that comes with Jess

Each is a folder of [jess/skills/shipped/](../../jess/skills/shipped/theme/SKILL.md), a `SKILL.md` and its
`example.json`, within [the limits](../as-built/skills.md#a-skill). `tests/test_skills.py` checks them, and that each
has an example.

- **It reaches every instance,** at its first use after the release: put together with the user's version if they
  changed it ([as built](../as-built/skills.md#those-that-come-with-jess)).
- **The `theme` skill repeats** the tokens of `web/design/tokens.json`, the class names and the rules of
  [DESIGN.md](../design/DESIGN.md#themes), as Jess can't read them. Nothing checks that they agree, so change it with
  them.

## Limits

| What | At most |
| --- | --- |
| files in one change | 20 |
| a check's run, of which a change has two | 5 minutes, 1 GB of memory |
| installing the packages | 10 minutes, and 512 MB once installed |
| one run of a script | 2 minutes unless the call asks for more, up to 30 |
| what a script gives back | 100,000 bytes; more goes in a file |
| calls of Jess's tools in one run | 1,000 |
