# Brain

Linked Markdown pages that you and Jess both write (features §16, §16b; tech §6.2; D136 to D138, D172; migrations 0059,
0063 and 0089). Part of the [backend](backend.md); in the API and in [runs](#in-runs); its screen is
[the Brain](web-brain.md#the-brain), where a person's page also has [what is known of them](people.md).
`jess/commands/brain/`. A page in `people/` or `companies/` is also [a person or a company](people.md).

## A page

One file in `brain/` of the [data repository](backend.md#data-repository), named by its path there:
`companies/Contoso.md`. Its folder says its kind: `people/`, `companies/`, `projects/` and `notes/`; a page in any other
folder is a note. The core facts page is `Core facts.md`, at the top.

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

- **The format** is read and written by one module (`page.py`; an entry of a list in `entries.py`, a fact's line in
  `known.py`). A page is its lines: a change touches those it is about, and every other byte stays, line breaks and
  bytes that aren't UTF-8 included. A page by hand may have any shape. A person's or a company's also holds its row's id
  in the frontmatter, `jess_id` ([People](people.md#one-for-each-page)).
- **A fact** is an entry of the list under `Facts`, with the indented lines after it. It ends with how Jess knows it:
  `stated` (`you said`), `inferred` (`worked out`, and from what) or `claimed` (`claimed by`, and whose claim). Only the
  last parentheses count, and what Jess writes is put on one line, so a claim can't be worded to pass for something you
  said. A line with no such ending was written by hand: you said it.
- **Links** are `[[Marta]]`, or `[[people/Marta]]` where two pages share a name; of two, the one in the same folder
  comes first. A link to a page that doesn't exist leads nowhere (`path: null`).
- **Names:** no hidden name, and none of `\ / : * ? " < > | [ ] # ^`, on 100 characters at most. A file put there by
  hand under another name, or that isn't `.md`, is committed but is no page.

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
| `brain.choose_fact` | `POST /page/facts/choose` | your answer to [Which is right?](#which-is-right): the facts that are right, or none |
| `brain.merge_pages`, `brain.mend_link`, `brain.ask_which` | none | [the weekly tidying's](#kept-in-order) |

`GET /api/brain` gives the folders with their counts and pages, `GET /page?path=` a page with its text, its version, its
facts typed, those that contradict each other (`conflicts`) and its links both ways, and `GET /page/history?path=` its
latest 200 commits, a deleted page's too. A fact is named by its text; `404 fact_not_found` once it is gone. In the API
you are the one who writes, so a fact is always `stated`; a run's is checked by the commands ([below](#in-runs)).

- **What you write is said by you:** in a page you save, a fact line that is new or changed gets `(you said, <today>)`,
  whatever it said of itself. A line left as it was, moved or not, keeps its own, and its bytes that aren't UTF-8, which
  the API shows as `�`. In one Jess saves, a new line that doesn't say how it is known was worked out.
- **Never overwritten blindly:** a save over a newer version, yours or Jess's, is refused with both texts
  (`409 page_changed`). The other commands apply to the page as it is now, so they keep what was written meanwhile; a
  file that changes on the disk while one writes is read again and the change applied again, three tries in all
  (`409 changed_meanwhile`).
- **The core facts page** holds 3,000 characters at most, everything counted (`CORE_FACTS_CAP`). A write over it answers
  `422 too_long` with the `length` and the `cap`, and changes nothing. It needs no creating: the first fact or save
  writes it.
- **No text of a fact in Activity or a commit's message:** a forgotten fact is nowhere in the page. Its old versions
  stay in git's history, which is how undo brings it back.
- **Notes from elsewhere** become pages, or are added to one, by your yes to [a part of an import](imports.md#notes).
  Lines you said you wrote are yours; any other page says whose claim it is. `adding.py` adds text to a page without
  changing a line of it.

## In runs

What Jess remembers and recalls by itself. The tools are in `jess/tools/brain.py`; the rules are in the commands
(`in_runs.py`), whatever a tool or a prompt says.

| Tool | Given to | What it does |
| --- | --- | --- |
| `brain_search`, `brain_read` | every run | the pages that answer, each with a passage; a page whole, by its path or name |
| `brain_remember` | all but sub-runs | a fact kept once on its page, made when there is none (`keeping.py`); of several people with the name, by the person's id |
| `brain_link`, `brain_correct`, `brain_forget` | all but sub-runs | as the commands |

- **How Jess knows a fact is set by code.** `stated` takes words of yours (`said`), which are looked for in your
  messages of the run's own chat; without them it is `inferred`. Words Jess wrote around your answer to a card, an
  option it wrote, a reply and another chat's messages don't count. Code finds your message; how the fact is reworded
  from it is the model's.
- **After reading someone else's words**, a run adds `claimed` facts at once, with their source. What you typed there is
  `stated` only as whole sentences of yours, as you wrote them, since a part of one may say the opposite. Correcting,
  forgetting and any change of the core facts are refused (403 `needs_yes`): the tools raise a card instead
  (`proposals.fact`), which shows the whole text. Your yes makes it something you said, and is refused when the page
  changed since (`changed_since_asked`). One that would take the core facts over their cap raises no card: Jess gets the
  size, as for a write.
- **A fact found in a file or a thread** is added as `claimed`, by who said it, when you keep it on
  [the source's card](sources.md#going-through-it), or at once if you allowed that.
- **A run never writes a page's text:** it starts an empty page and adds facts (403 `facts_only`), so each says how it
  is known.
- **A fact is there already** when the page says the same but for its own name, capitals, quotes and the punctuation
  around words: "Marta prefers email" on Marta's page is "Prefers email". Any other sign counts: "€500" isn't "$500".
  Only a stronger word changes it.
- **Where it comes from** is in `fact_sources`, by the hash of its text: the run and, for what you said, the message. It
  follows a page that is renamed or [merged](#kept-in-order), and a fact whose link changed. Nothing shows it.
- **Whose words a page holds** (`loaded.py`): one with a claim is someone else's, whole, so it is checked, marked and
  taints the run ([outside words](outside-words.md)). So is one a tainted run named, and one that links to it.
  Confirming or deleting its claims clears the first; a name a tainted run gave stays someone else's.
- **What was read** is in `run_sources` (kind `page`), for each page a search or a read gave, with the projects, people
  and companies it links to, and itself when it is one. [Confidentiality](effects.md#pages-of-the-brain) reads them.
- **The core facts** (`core.py`) are in the stable part of a chat's turn, a background agent's, the sorting's and the
  splitting's prompts, and those of [going through a source](sources.md#going-through-it), and in their sources. What a
  text for someone else gives away of them is [a warning](effects.md#the-core-facts). They never hold a claim, and a
  fact of another kind named "Core facts" is refused. A write over the cap gives Jess the size, and it shortens them
  with the same tools. When the file can't be read, the run goes on without them.
- **When the brain can't be searched**, the tool says so and code ends the chat's reply with a line that says it too.
  Without GBrain, `way: files` tells the model that only words were looked for.
- **Before a long chat is shortened**, its facts are kept by the same rules ([chat](chat.md)).
- **Parts marked for Jess:** on a page with any, a run writes in them and nowhere else
  ([routines](routines.md#on-a-page)).

## Kept in order

`jess/commands/tidying/` (D172): the routine `brain.tidy`, Sundays at 05:00 [where you are](trips.md), or as
[moved in Automations](time-engine.md#automations). It turns on by itself once the brain has a page and Jess has a key
for the models.

- **Code finds what to look at** (`looking.py`): the pages changed since they were last looked at (`tidied_pages`, by a
  hash of the text and of the links that lead nowhere).
  - Beside each go the pages that may be the same person or thing, by a known address both have or by names that are
    nearly the same ("Marta" and "Marta Lind", or one sign apart, never with other numbers), and those a link to nothing
    may have meant.
  - A link is given to the model only with every page it may mean.
  - A changed page with two facts or more is read for what contradicts.
  - The rest is noted as looked at without a model, and a week with no change is skipped.
- **One group a run** (`tidying_run.py`, job `brain.tidy_run`): at most 5 pages, and 50 groups a week. One typed call of
  the model for `classifier`, with no tool, names the pages that are the same, the links and the pages they meant, and
  the facts that can't both be true, all by the numbers it was given. What failed, or went over the spending limit,
  waits for the next Sunday. So does a page someone else changed while the model was answering. Claims go through the
  [gate](outside-words.md) and taint the run.
- **Only pages Jess wrote are changed** (`written.py`): not one line of them was written by you, whether typed,
  confirmed, chosen or brought back by Undo.
  - A `type:` you changed, or such a line in the text, counts.
  - A fact you said in a chat is a line Jess wrote: its page may be merged, and the fact stays one you said.
  - A line whose origin isn't known is yours.
  - The commands check it themselves for every page they would touch, those whose link would only follow included, and
    refuse the whole change (403 `yours_too`).
  - The core facts, a page with parts marked for Jess and one a routine writes on or copies are never changed. So two
    pages you parted with Undo are never merged again.
- **Merged** (`merging.py`): the page that says more takes the other's facts, history, links and text, or the other way
  round when that is refused, as when a line of yours links to the page that would go.
  - Each fact keeps how it is known and where it comes from; of two that say the same, the stronger word stays.
  - The links follow, and so does the row of [the person or company](people.md), with the passages of
    [files](sources.md) about them.
  - A name alone doesn't make two people one: when each has a known address the other hasn't, they stay two (409
    `not_the_same`).
  - In a run that read claims, any difference is enough. So do two people with different companies, or who both have
    hours or a rhythm.
- **Mended:** a link to nothing leads to the page it meant. One to a page nobody wrote yet stays.
- **One Undo** brings back all a run merged and mended. Each question it asked is a change of its own, so that Undo
  leaves it.

### Which is right?

Two facts of a page that contradict each other are a question at the top of it, whoever wrote them: no card, no
notification. They are in `fact_conflicts`, by the hashes of their texts, so the question goes when the page no longer
says both. The fact you choose becomes one you said and the other goes; Both makes both yours; Leave it changes nothing.
The same two never ask again. The core facts are never asked about.

Tests: `tests/test_tidying.py` and `tests/test_tidying_reading.py`; `tests/test_run_table.py` holds the run to its
commands.

## Files, commits and undo together

`recorded.py`. The files are the record. The table `brain_pages` holds one row per page with its version, the id git
gives its content (its blob), and no text.

- **One commit per change**, at once, with Activity's summary as its message. The row, the file and the commit are
  written in the command's transaction, under a lock on the brain that it holds until its end. Should the transaction
  fail after that, the file goes back, with a commit that says so. One cancelled while the file is written waits for
  that to end, then takes it back.
- **Undo** puts the row back, then the file its version names, from git's history, in one commit. A page changed since,
  by hand included, refuses it (`changed_since`), as any row would.
- **Outside edits:** before each command, before an undo, and each night just before the
  [backup](backups.md#local-backups), what differs from the last commit in `brain/` is committed as "outside edit" and
  recorded as one change of yours, which can be undone.
  - Its new and changed fact lines become something you said.
  - A file you renamed keeps its row when it is surely the same page (`named.py`, `outside.py`). After a
    [restore](updater.md), the files may be older than the rows: a row whose file is gone goes too, unless a file holds
    its id.
  - A process that dies between the commit and the end of its transaction leaves a page newer than its row: it is
    recorded the same way, and nothing is lost.
- **Never outside `brain/`** (`files.py`): a path is plain names only (`422 page_path`), and a link on the disk is never
  followed, whether it is the file, a folder on the way or `brain/` itself (`503 brain_unavailable`, as when the files
  or git fail).

## Search

`search.py`: one function, `search_brain`, for the API and for [runs](#in-runs). `GET /api/brain/search?q=&limit=`
answers the pages, the best first, each once, with a passage and a score, which compares pages within one answer only.
`python -m jess brain-search "words"` prints the same.

- **`way` says how it searched:** `meaning`, `words` (no model for it, or its call was refused, as at the spending
  limit) or `files` (GBrain didn't answer within 8 seconds, or its index is being built: the words are looked for in the
  files).
- **GBrain** ([the `brain` container](stack.md)) ranks the pages. Of its answer only the page, the passage and the score
  are read (`index.py`); the parts it writes for agents never are.
- **The files have the last word.** A passage keeps only the lines that are in the page now, so nothing GBrain wrote
  inside one gets through, and a page that is gone or no longer says it is left out. A page that holds every word but
  isn't in GBrain's answer, as one it hasn't read yet, is added after its results.
- **By words**, a page's name counts as its text, case and accents don't, and a rarer word counts more. A page found by
  its name alone shows its first line that isn't a heading.

Tests: `tests/test_brain_search.py`, on answers in the form GBrain gives, with its notices.

## An answer

`answer.py`, for the Brain's search once you press Enter: `GET /api/brain/answer?q=`. The pages are those `search_brain`
finds, the best 8 at most, each cut at 12,000 characters. One typed call of the model for conversations reads them and
nothing else, in a run of kind `model` that has no tools. When the search finds no page, no model is called.

- **The answer** is null when none of the pages has it. Otherwise it comes with the files it was read from: code refuses
  a file or a fact that wasn't given, the call is asked again once, then fails.
- **How sure it is:** the model names the facts it rests on, and code takes the weakest of them, with its source. The
  model can only make it less sure than that. When it names no fact, as for something in the rest of a page's text, the
  model's word counts only when it is weaker than `stated`. Otherwise how sure it is isn't known: `confidence` is null,
  and the screen says so.
- **Someone else's words** go through the [gate](outside-words.md) before the model reads them, and are marked
  (`jess/outside/pages.py`). Of a page whose claims are all among its facts, only the claims are, so one held back
  leaves the rest to read. Any other page that is [someone else's](#in-runs), by its name, a link or a claim elsewhere
  in it, is checked and marked whole. Each page is a source of the run, and taints it as in any other. When something
  was held back, or couldn't be checked, `left_out` says so.
- **Refused:** 409 `over_limit` (it counts as background work), `no_model`, `no_model_key` or `model_gone`; 503
  `models_rest` when [all its models rest](models.md#models-and-costs); 502 when the model fails. The run's output keeps
  neither the question nor the answer, and a key in the question is taken out.

Tests: `tests/test_brain_answer.py`.

Tests of runs: `tests/test_brain_of_runs.py` (what no run may write, the cards, the cap) and
`tests/test_brain_in_chats.py` (recall in another chat, taint, sources, the stable part, shortening).

Tests of the pages: `tests/test_brain_page.py` (the format), `tests/test_brain.py`, `tests/test_brain_files.py` (the
files, taken back or refused), and every command's undo in `tests/test_commands.py`.
