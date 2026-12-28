"""
The script library (tech §4.6): the code Jess writes for you, one Python package in `skills/` of the data repository.

What is here works on a `Tree`, the library's files by their paths, and on the sandbox. Nothing here writes in the data
repository or in the database: `jess.commands.library` does. No code of the library ever runs in this process.

- `tree`: which files are the library's, and the name of a whole version of it. `seed/`: what a new instance starts with.
- `graph`: who uses what, so which tests a change runs. `described`: what a script says of itself, read without running it.
- `checks`: format, lint, types and tests, in the sandbox without network (`programs/`).
- `merging`: a change made on an older version, on the new one. `bench`: what a check works with.

The layout and its rules: docs/guides/scripts.md. As built: docs/as-built/scripts.md.
"""
