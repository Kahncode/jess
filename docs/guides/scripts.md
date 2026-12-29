# The script library

How the code Jess writes for you is laid out and written ([tech §4.6](../spec/technical/04-ai.md), D22, D163). It is one Python project in the data repository, apart from Jess's own code, with the same tools and the same standards. What is built around it: [as built](../as-built/scripts.md).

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

- **Only `shared/` and `scripts/` are written in.** A module's name is in lower case, with digits and underscores, 60 characters at most. `library/needs.py` and the `__init__.py` files are Jess's own.
- **`pyproject.toml`'s `dependencies` and `uv.lock` are written by code,** from what the modules declare. A package that no module needs any more goes.
- **A new instance starts** with three shared modules: `amounts` (reads and writes an amount in any common form), `dates` (reads a date in English, French or Spanish) and `tables` (CSV with any separator).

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

- **`Given`, `Answer` and `run`** are what is called. Both types are Pydantic models: what goes in and what comes out are checked against them.
- **The docstring's first paragraph** says in plain words what it does, in 160 bytes at most: every conversation reads it. A shared module has one too.
- **It starts in the folder of the task's files,** which it may read and write. It has no network.
- **What it needs** is said once, written out, as code reads it without running it:

```python
from library.needs import Needs

NEEDS = Needs(packages=("openpyxl>=3.1",))
```

  A package is a name, its extras and its versions, never an address or a path. `tools`, `hosts` and `keys` can be written, but a script that declares any is refused: scripts can't use them yet.

## Rules

- **A script imports `library.shared` and never another script.** What two scripts need goes in `library/shared/`.
- **Every script and every shared module has its tests,** in `<name>_test.py` beside it, as functions or in classes. A file where no test passes, a skipped test, and one expected to fail all count as failures.
- **Format, lint and types** are held to the project's own `pyproject.toml`: ruff with nearly every rule, and pyright.
- **A change runs the tests of all that uses it.** One to a shared module runs those of every script on it. One to `pyproject.toml` or `uv.lock` runs all.

## Changing what a new instance starts with

It is [jess/library/seed/](../../jess/library/seed/pyproject.toml), a project of its own: ruff takes its settings, and Jess's pyright and pytest leave it out.

- **Check it:** `uv run pytest tests/test_library_checks.py -n 0` runs the library's own checks on it.
- **Lock it again,** after changing its `pyproject.toml`: `uv lock --project jess/library/seed`. It takes no version under 7 days old.
- **Its lock also makes the sandbox's image:** ruff, pyright, pytest and Pydantic are installed there from it, by hash. Dependabot proposes newer ones.
- **It reaches new instances only.** One that has a library keeps its own.

## Limits

| What | At most |
| --- | --- |
| files in one change | 20 |
| a check's run, of which a change has two | 5 minutes, 1 GB of memory |
| installing the packages | 10 minutes, and 512 MB once installed |
| one run of a script | 2 minutes unless the call asks for more, up to 30 |
| what a script gives back | 100,000 bytes; more goes in a file |
