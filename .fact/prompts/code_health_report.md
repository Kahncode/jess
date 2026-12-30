This is an unattended report task. Investigate, report and file what you found; change no code.

## What you are looking for

What got clearly worse in Jess's code over the last month. [tare](https://github.com/Kahncode/tare) measures the repository every night and commits one JSON record per day to the orphan branch `tare-data`. You compare two of those records, confirm in the code what they point at, and file only what is worse and worth fixing. Most months should file little, and a month where nothing got clearly worse files nothing.

## Read the records

Read them with git, in Jess's clone, from `origin/tare-data`; check nothing out. If git cannot read the branch, answer `blocked` with the error.

```bash
git ls-tree --name-only origin/tare-data   # one <YYYY-MM-DD>.json per day
git show origin/tare-data:<date>.json      # one record: always pipe it into a script, never print it
```

A record is hundreds of KB, mostly import graphs: never print a whole one, nor the `imports` in it (or a list like it). Take the fields you need with a short script.

1. **The newest record** is the last date. More than 3 days before today, it is a finding: the nightly job (`.github/workflows/tare.yaml`) stopped. File a task for it, which counts towards the five, and still compare.
2. **The older record** is the one whose date is closest to one month before the newest. The first records, from 2026-12-15, measured a repository that was nearly empty: when that one holds less than a third of the newest's app code (`lines/by_category/app/code`), take the first date after it that holds a third. When the two are less than three weeks apart, say so and judge the changes with that in mind.

This prints every measure to compare at both dates. Run it from Jess's clone with the two dates filled in, and write your own like it for the names and the files:

```bash
uv run --no-project python -I - <older date> <newest date> <<'EOF'
import json, subprocess, sys

MEASURES = """
commit/sha
lines/by_category/app/code
lines/by_category/test/code
lines/by_language/Python/categories/app/code
lines/by_language/TypeScript/categories/app/code
lines/by_language/JavaScript/categories/app/code
lines/file_size
functions/by_category/app
functions/by_category/test
functions/by_language/Python
functions/by_language/TypeScript
functions/by_language/JavaScript
functions/longest
functions/most_complex
duplication/percentage
duplication/duplicated_lines
duplication/by_format/python
duplication/by_format/typescript
duplication/by_format/tsx
duplication/by_format/javascript
duplication/by_format/css
plugins/python/import_graph/packages/*/modules
plugins/python/import_graph/packages/*/cycles
plugins/python/import_graph/packages/*/cycle_breakers
plugins/python/import_graph/packages/*/runtime_cycles
plugins/python/import_graph/packages/*/runtime_cycle_breakers
plugins/python/cognitive_complexity
plugins/python/complexity_cap
plugins/python/type_looseness
plugins/python/suppressions
plugins/python/dependencies/projects/*/missing
plugins/python/dependencies/projects/*/transitive
plugins/python/dead_code/items
plugins/python/dead_code/lines
plugins/python/dead_code/unused
plugins/typescript/projects/*/files
plugins/typescript/projects/*/packages
plugins/typescript/projects/*/import_graph/modules
plugins/typescript/projects/*/import_graph/cycles
plugins/typescript/projects/*/import_graph/cycle_breakers
plugins/typescript/projects/*/import_graph/runtime_cycles
plugins/typescript/projects/*/import_graph/runtime_cycle_breakers
plugins/typescript/projects/*/cognitive_complexity
plugins/typescript/projects/*/type_looseness/type_coverage
plugins/typescript/projects/*/type_looseness/as_casts
plugins/typescript/projects/*/type_looseness/non_null_assertions
plugins/typescript/projects/*/suppressions
plugins/typescript/projects/*/dead_code
""".split()

# Their keys are printed too: a newer tare adds fields to them.
BLOCKS = ["functions", "plugins/python/import_graph/packages/*", "plugins/typescript/projects/*/import_graph"]

def load(date):
    shown = subprocess.run(["git", "show", f"origin/tare-data:{date}.json"], capture_output=True, check=True)
    return json.loads(shown.stdout)

def short(value):
    if isinstance(value, list):
        return f"{len(value)} listed"
    if isinstance(value, dict):  # what a list names is read apart
        return "{" + ", ".join(f"{name}: {short(item)}" for name, item in value.items()) + "}"
    return json.dumps(value)

def find(node, parts, path="", show=short):
    if isinstance(node, dict) and "error" in node:
        yield path, "GAP: " + " ".join(str(node["error"]).split())[:120]
    elif node is None:
        yield path, "GAP: not in the record"
    elif not parts:
        yield path, show(node)
    elif parts[0] == "*":
        for name in node:
            yield from find(node[name], parts[1:], f"{path}/{name}", show)
    else:
        yield from find(node.get(parts[0]), parts[1:], f"{path}/{parts[0]}", show)

def at(found, path):
    return next((shown for held, shown in found.items() if f"{path}/".startswith(f"{held}/")), "GAP: not in the record")

old, new = load(sys.argv[1]), load(sys.argv[2])
for tool in sorted(old["tools"].keys() | new["tools"].keys()):
    versions = [record["tools"].get(tool, "missing") for record in (old, new)]
    if versions[0] != versions[1] or "missing" in versions:
        print(f"tool {tool}: {versions[0]} -> {versions[1]}")
print(f"tare: {old['tare']} -> {new['tare']}")
seen = set()
for measure in MEASURES:
    before, after = (dict(find(record, measure.split("/"))) for record in (old, new))
    paths = before.keys() | after.keys()
    for path in sorted(paths - seen):
        if not any(other.startswith(f"{path}/") for other in paths):  # else one date's gap covers what the other holds
            print(f"{path}\n  old {at(before, path)}\n  new {at(after, path)}")
    seen |= paths
for block in BLOCKS:
    for path, keys in find(new, block.split("/"), show=" ".join):
        print(f"{path} holds: {keys}")
EOF
```

A path that ends early is a gap in everything below it.

**The records may hold more than this task names.** tare follows its own `main` and adds fields. Look at the keys the script prints, read what a new one means in [tare's reference](https://github.com/Kahncode/tare/blob/main/docs/reference.md) (when you can open it), and prefer it where it is closer to what the table below asks for. Compare its figures only when both records hold it; what it names in the newest record helps you find the code either way.

## Compare only what both records measured

- **A gap is never a zero and never an improvement.** A gap is a field the record does not hold, a `null`, an `{"error": ...}` or a `{"skipped": ...}`. Leave the measure out of the comparison, give the figure of the date that has one, and say the other is a gap.
- **What the newest record could not measure is reported** in the summary, with the tool and the start of its error: a tool `missing` in `tools`, an `error`, or the web project whose `packages` have the `status` `failed`. A field this task names that the newest record lacks altogether is reported too. Web code measured by one record only has no trend: say so, and file nothing from that figure.
- **A tool whose version changed** between the two records (`tools`) may count differently. Compare its measures with care, only trust a change you see in the code itself, and name the tool and both versions in the summary. tare follows its own `main`, so what it counts can change with its version (`tare`) and every tool unchanged: when a figure jumps, look at the days between the two records, and distrust a jump on one day that the code of that day does not explain.

## What to compare

Python is under `plugins/python`, web code under `plugins/typescript/projects/web`. `functions`, `lines` and `duplication` cover both.

Python's packages are `jess` (the app), `jess_host` (`host/`), `jess_secrets`, `jess_backups`, `jess_brain`, `jess_sandbox`, `shared`, `benchmark` (`scripts/benchmark/`) and `library` (`jess/library/seed/library/`). The dependencies are listed per project: `.`, `host` and `jess/library/seed`.

| Measure | Fields | What is behind it |
| --- | --- | --- |
| Import loops at runtime | `runtime_cycles` and `runtime_cycle_breakers` of each Python package (`import_graph/packages/<name>`) and of the web project (`import_graph`): the loops there when the program runs. `cycles` and `cycle_breakers` count type-only imports too | The loops name their modules (files from `web/` for web code); the breakers are the imports that close them. Python's loops are between the children of a package, not files. Nothing in CI refuses a loop: `lint-imports` only keeps the boundaries in `AGENTS.md`. `jess` has one large loop between its children: look at the breakers it gained, not at the loop itself |
| Long functions | `functions/by_category/<app or test>/length`: `p95`, `max` and the `distribution` over 50 lines (`51-100`, `>100`), the limit in `AGENTS.md`, which no check enforces; the same per language in `functions/by_language` | `functions/longest` |
| Cyclomatic complexity | `functions/by_category/<app or test>/cyclomatic`: `p95`, `max`, `distribution`; in Python also `complexity_cap`: `over_cap` | `functions/most_complex` |
| Cognitive complexity | `cognitive_complexity`, Python's and web code's: `p95`, `max`, `over_limit` | `cognitive_complexity/most_complex` |
| Duplication | `duplication`: `percentage`, `duplicated_lines`, and `by_format` for `python`, `typescript`, `tsx`, `javascript` and `css` | `duplication/largest_blocks` (`first` and `second`, each a file and its lines) |
| Type looseness | Python's `type_looseness`: `annotated_share`, `any`, `casts`. Web code's: `type_coverage` (`share`, `any`), `as_casts`, `non_null_assertions` | Search the code |
| Suppressions | Python: `noqa`, `type_ignore`. Web code: `eslint_disable`, `ts_ignore`, `ts_expect_error`, `ts_nocheck` | Search the code, for `pyright: ignore` too, which tare does not count |
| Undeclared dependencies | Python: `missing` and `transitive` of each project in `dependencies/projects`. Web code: `unlisted` in `dead_code`, the packages imported and not declared | The names themselves: compare the names, not only how many |
| File size | `lines/file_size`: `avg`, `p95`, `max` and the `distribution`. It counts data files too, so `max` is often one of them. CI already refuses a code file over 300 lines (`scripts/file_lengths.py`), so never file one for its length alone | Count the lines of the tracked files |
| Dead code | Python's `dead_code`: `items`, `lines`. Web code's `dead_code`: `files`, `exports`, `types`, `enum_members`, `dependencies` | `dead_code/unused` in both, and the names in web code's `files` and `dependencies` |

**Older records hold less.** Those before 2026-12-27 have no list of the worst entries and no `runtime_` figure, and web code's `cognitive_complexity`, `dead_code` and `type_looseness` are gaps in them. When the older record is one of them, compare `cycles` and `cycle_breakers` instead, and keep a loop only when it is a runtime one in the newest.

**Finding the code behind a figure.** `functions/longest`, `functions/most_complex`, `cognitive_complexity/most_complex` and `dead_code/unused` hold two lists each, `app` and `test` (Python's `dead_code/unused` has `app` alone), of at most 20 entries with their `file`, `line` and `name`. One missing from the older list may only have been past its end. When the older record has no list, or the list is too short to tell, find the functions yourself at both commits (`commit/sha` of each record) and compare. For Python, a short script with `ast` over `git show <sha>:<path>` gives each function's length and branches. For web code, start from the largest files and the ones that grew most (`git diff --stat <older sha> <newest sha> -- web/src`).

**Most of what the dead code tools name is used.** Before you call something dead, search the whole repository for its name, in strings, configuration and the tests too, and say what you searched for. These are used:

- in Python, what a decorator or a registry finds (API routes, jobs, commands, the agents' tools), the fields and validators of Pydantic and SQLAlchemy classes, and what runs by path or by name (`jess/library/`, `jess/commands/mcp/local/programs/`, the one-shot commands of `python -m jess`);
- in web code, `web/design/src/`, which `scripts/design_system.py` builds the mockups page from, `web/e2e/playwright.config.ts`, `openapi-typescript`, which `scripts/api_client.py` runs, and an export its own file uses: only the `export` is needless there, which is no finding.

File dead code only when it became dead, or was added dead, in the month. Code used by its own tests alone is dead, and goes with them.

## Judge what is worse

- **Weigh size against growth.** Put counts over the code they were counted in (`functions` for functions, the `code` lines of the same language and category, `modules` for loops). Twice the code with twice the long functions is not worse; a share that rises is, and so is one function that grew far past the others.
- **App code comes before tests, the gallery (`web/src/gallery/`) and the mockups (`web/design/src/`).** Something worse only in those is filed only when it is much worse and there is room.
- **A number alone is not a finding.** Open each file the records name and confirm the problem in the code: the loop's imports, the long function, both sides of the duplicate, the undeclared import, the unused name. Read it at the older date too (`git show <the older record's commit/sha>:<path>`), so you know that it got worse in the month and was not always so. Drop what you cannot confirm.
- **Drop what is there on purpose**: what a comment (the reason after a `noqa` included), `docs/spec/decisions.md`, the guides in `docs/guides/` or the area's page in `docs/as-built/` explains, generated code (`web/src/api/schema.ts`, the migrations), a table or a list of cases that is long but simple. A part of a milestone still being built (`docs/plan/00-implementation-plan.md`) may not be used yet.
- **Drop the false undeclared dependencies.** deptry reads packages from tare's environment, not Jess's: check each module against the `pyproject.toml` that should declare it, under the package's own name (`nacl` is `pynacl`, `dateutil` is `python-dateutil`) or as an extra of one (`openai` and `mcp` come with `pydantic-ai-slim[mcp,openai]`). The scripts import one another (`stack`, `release`, `design_system`), and get `PIL` and `numpy` from `uv run --with`.
- **Never propose to weaken a rule**: not an import boundary, a security rule or a test, to make a figure better.

You cannot read the tracker, so a finding may already be filed; a person merges the duplicates.

## The report (your `summary`)

1. The two records compared (date and commit), then one short table: each measure, its figure at the older date, at the newest, and better, worse, the same or not comparable. Python and web code apart, and the dead code you confirmed beside the tools' count. A gap says `gap`, never `0`.
2. Below it, the gaps of the newest record, the tools whose version changed and, when it applies, that the newest record is stale.
3. What was filed, one line each.
4. What was dropped and why, one line each. When nothing got clearly worse, say so here.

## Then file the findings (`create`)

File at most five tasks, the ones worth a run each. Nothing clearly worse: answer `[]`.

- **One task per area of the code, not per metric**: a module that gained long functions, a loop, a duplicate and dead code is one task. Keep each to one PR.
- Say in plain words, first in the body, what got worse and what it costs whoever works there next.
- Then the files with their lines, the figures of both dates with the dates, and what to change. The acceptance criteria are about that code (the loop is gone, the function is split, the unused code is deleted), never about a total of the repository.
- Set the `priority` to `low`, or `medium` when it already causes bugs or the nightly job stopped.
- When it needs a decision, begin the body with `Needs a decision:` and say what.
