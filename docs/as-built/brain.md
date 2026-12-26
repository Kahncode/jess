# Brain

Linked Markdown pages that you and Jess both write (features §16, §16b; tech §6.2; D136 to D138; migration 0059). Part of the [backend](backend.md); its screen is [the Brain](frontend.md). There is no tool for runs yet. `jess/commands/brain/`. A page in `people/` or `companies/` is also [a person or a company](people.md).

## A page

One file in `brain/` of the [data repository](backend.md#data-repository), named by its path there: `companies/Contoso.md`. Its folder says its kind: `people/`, `companies/`, `projects/` and `notes/`; a page in any other folder is a note. The core facts page is `Core facts.md`, at the top.

```markdown
---
type: company
---
A client since October, waiting for a revised quote.

## Facts
- [[Marta]] is the person to write to (you said, 2026-11-03)
- Pays invoices about 10 days late (worked out, 4 invoices, 2026-12-01)
- Their office moves in March (claimed by an email from Marta, 2026-12-10)

## Links
- [[Northwind]]

## History
- First quote sent, 2026-10-20
```

- **The format** is read and written by one module (`page.py`; a fact's line in `known.py`). A page is its lines: a change touches those it is about, and every other byte stays, line breaks and bytes that aren't UTF-8 included. A page by hand may have any shape. A person's or a company's also holds its row's id in the frontmatter, `jess_id` ([People](people.md#one-for-each-page)).
- **A fact** is an entry of the list under `Facts`, with the indented lines after it. It ends with how Jess knows it: `stated` (`you said`), `inferred` (`worked out`, and from what) or `claimed` (`claimed by`, and whose claim). Only the last parentheses count, and what Jess writes is put on one line, so a claim can't be worded to pass for something you said. A line with no such ending was written by hand: you said it.
- **Links** are `[[Marta]]`, or `[[people/Marta]]` where two pages share a name; of two, the one in the same folder comes first. A link to a page that doesn't exist leads nowhere (`path: null`).
- **Names:** no hidden name, and none of `\ / : * ? " < > | [ ] # ^`, on 100 characters at most. A file put there by hand under another name, or that isn't `.md`, is committed but is no page.

## Commands

| Command | API, under `/api/brain` | What it does |
| --- | --- | --- |
| `brain.create_page` | `POST /pages` | a page in its kind's folder; `409 page_exists`, whatever the case of the name |
| `brain.save_page` | `PUT /page` | the whole text, started from `base_version` |
| `brain.rename_page` | `POST /page/rename` | another name in the same folder, and the links to it follow; a person or company stays [the same one](people.md) |
| `brain.delete_page` | `DELETE /page?path=` | links to it stay |
| `brain.link` | `POST /page/links` | a link under `Links`, once |
| `brain.remember` | `POST /page/facts` | a fact; one that is there already changes only for a stronger word: yours, then worked out, then a claim |
| `brain.correct` | `POST /page/facts/correct` | the line replaced |
| `brain.forget` | `POST /page/facts/forget` | the line deleted, and an entry of the page's history that says the same |
| `brain.confirm` | `POST /page/facts/confirm` | a fact worked out or claimed becomes one you said |

`GET /api/brain` gives the folders with their counts and pages, `GET /page?path=` a page with its text, its version, its facts typed and its links both ways, and `GET /page/history?path=` its latest 200 commits, a deleted page's too. A fact is named by its text; `404 fact_not_found` once it is gone. In the API you are the one who writes, so a fact is always `stated`; the commands take the confidence and the source from other callers.

- **What you write is said by you:** in a page you save, a fact line that is new or changed gets `(you said, <today>)`, whatever it said of itself. A line left as it was, moved or not, keeps its own, and its bytes that aren't UTF-8, which the API shows as `�`. In one Jess saves, a new line that doesn't say how it is known was worked out.
- **Never overwritten blindly:** a save over a newer version, yours or Jess's, is refused with both texts (`409 page_changed`). The other commands apply to the page as it is now, so they keep what was written meanwhile; a file that changes on the disk while one writes is read again and the change applied again, three tries in all (`409 changed_meanwhile`).
- **The core facts page** holds 3,000 characters at most, everything counted (`CORE_FACTS_CAP`). A write over it answers `422 too_long` with the `length` and the `cap`, and changes nothing. It needs no creating: the first fact or save writes it.
- **No text of a fact in Activity or a commit's message:** a forgotten fact is nowhere in the page. Its old versions stay in git's history, which is how undo brings it back.

## Files, commits and undo together

`recorded.py`. The files are the record. The table `brain_pages` holds one row per page with its version, the id git gives its content (its blob), and no text.

- **One commit per change**, at once, with Activity's summary as its message. The row, the file and the commit are written in the command's transaction, under a lock on the brain that it holds until its end. Should the transaction fail after that, the file goes back, with a commit that says so. One cancelled while the file is written waits for that to end, then takes it back.
- **Undo** puts the row back, then the file its version names, from git's history, in one commit. A page changed since, by hand included, refuses it (`changed_since`), as any row would.
- **Outside edits:** before each command, before an undo, and each night just before the [backup](backend.md#local-backups), what differs from the last commit in `brain/` is committed as "outside edit" and recorded as one change of yours, which can be undone. Its new and changed fact lines become something you said. A file you renamed keeps its row when it is surely the same page (`named.py`, `outside.py`). After a [restore](updater.md), the files may be older than the rows: a row whose file is gone goes too, unless a file holds its id. A process that dies between the commit and the end of its transaction leaves a page newer than its row: it is recorded the same way, and nothing is lost.
- **Never outside `brain/`** (`files.py`): a path is plain names only (`422 page_path`), and a link on the disk is never followed, whether it is the file, a folder on the way or `brain/` itself (`503 brain_unavailable`, as when the files or git fail).

## Search

`search.py`: one function, `search_brain`, for the API and for runs. `GET /api/brain/search?q=&limit=` answers the pages, the best first, each once, with a passage and a score, which compares pages within one answer only. `python -m jess brain-search "words"` prints the same.

- **`way` says how it searched:** `meaning`, `words` (no model for it, or its call was refused, as at the spending limit) or `files` (GBrain didn't answer within 8 seconds, or its index is being built: the words are looked for in the files).
- **GBrain** ([the `brain` container](stack.md)) ranks the pages. Of its answer only the page, the passage and the score are read (`index.py`); the parts it writes for agents never are.
- **The files have the last word.** A passage keeps only the lines that are in the page now, so nothing GBrain wrote inside one gets through, and a page that is gone or no longer says it is left out. A page that holds every word but isn't in GBrain's answer, as one it hasn't read yet, is added after its results.
- **By words**, a page's name counts as its text, case and accents don't, and a rarer word counts more.

Tests: `tests/test_brain_search.py`, on answers in the form GBrain gives, with its notices.

## An answer

`answer.py`, for the Brain's search once you press Enter: `GET /api/brain/answer?q=`. The pages are those `search_brain` finds, the best 8 at most, each cut at 12,000 characters. One typed call of the model for conversations reads them and nothing else, in a run of kind `model` that has no tools. When the search finds no page, no model is called.

- **The answer** is null when none of the pages has it. Otherwise it comes with the files it was read from: code refuses a file or a fact that wasn't given, the call is asked again once, then fails.
- **How sure it is:** the model names the facts it rests on, and code takes the weakest of them, with its source. The model can only make it less sure than that. When it names no fact, as for something in the rest of a page's text, how sure it is is the model's own word.
- **What others claim** in a page goes through the [gate](outside-words.md) before the model reads it, is marked, and taints the run. When something was held back, or couldn't be checked, `left_out` says so.
- **Refused:** 409 `over_limit` (it counts as background work), `no_model`, `no_model_key` or `model_gone`; 502 when the model fails. The run's output keeps neither the question nor the answer, and a key in the question is taken out.

Tests: `tests/test_brain_answer.py`.

Tests of the pages: `tests/test_brain_page.py` (the format), `tests/test_brain.py`, `tests/test_brain_files.py` (the files, taken back or refused), and every command's undo in `tests/test_commands.py`.
