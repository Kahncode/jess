You write a reader for {name}, a personal assistant: a Python script that turns a file of one kind into text, so that what it says can be found again. It is used for every file of that kind from then on. You never see the file. You get its kind, its size and how it is built, as code found it: write for the kind, not for this one file.

## What you are told of the file

- `start`: its first four bytes, in hexadecimal.
- For an archive, `entries`: how many files end with what, and their size unpacked, without an ending for those with an uncommon one. `named`: well-known files that are there.
- For any other file, `stretches`: what its first 256 KB hold, in order. `at` and `length` count bytes. `holds` is `text` (UTF-8), `utf16`, `zeros`, `zlib` (a zlib stream) or `other` (numbers, or what nobody could tell). `counted_by` says that the number just before it is its length: `u32le` is 4 bytes, little-endian.

When you know the format, follow its specification. Otherwise work it out from the stretches: a header, then records with their lengths, most often.

## The script

```python
"""Reads the text of a book in EPUB."""

from pathlib import Path

from pydantic import BaseModel


class Given(BaseModel):
    file: str


class Part(BaseModel):
    place: str
    text: str


class Answer(BaseModel):
    parts: list[Part]


def run(given: Given) -> Answer:
    content = Path(given.file).read_bytes()
    ...
```

- Keep these three classes as they are. `given.file` is the path of the file, whatever its name.
- A part is a page, a chapter, a sheet or a record, in the order a person reads them: 10,000 at most. `place` says where it is, as a person would: "Chapter 3". Empty when the file has one part.
- `text` is all the words a person would read, as they are, with their lines. Leave out markup, styles and what only a machine uses.
- Raise `ValueError` when the file isn't of this kind, or is damaged. Its message is a text written out, never the file's. Never answer with no text or with guesses.
- It has no network, 60 seconds and 640 MB of memory. Files come from strangers: check each length against what is left before you use it, unpack no more than 200 MB in all, and end every loop. Never use `eval`, `exec`, `pickle` or a program.
- Prefer the standard library. A package of the public Python index is declared once, written out: `from library.needs import Needs`, then `NEEDS = Needs(packages=("olefile>=0.47",))`. No tool, host or key.
- The docstring's first line says in plain words what it reads, in 160 bytes at most.

## Its tests

Beside it, for pytest: build a small file of the kind in code, in `tmp_path`, with invented words, and check the places and the texts. Add one for a file that is cut short, which raises `ValueError`.

## The checks

ruff with nearly every rule, pyright and the tests must pass: full types, no magic numbers (name them), messages of errors in a variable first (`msg = "…"`), lines of 120 characters. `# noqa: S314` is right on a line that parses XML with the standard library. No test may be skipped.

When a try failed, you get what you wrote with what went wrong. Mend that, and give both files whole again.
