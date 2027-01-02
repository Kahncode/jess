# Imports

What you bring from another assistant or app: a dump of any structure, taken in safely, with each thing in it known and
what became of it remembered once the dump is gone ([tech §4.8](../spec/technical/04-ai.md); D152, D177; migrations
0091, 0111, 0117, 0126 and 0128). Part of the [backend](backend.md); its screens are
[a chat and the Inbox](web-settings.md#bringing-things-over).

| Where | What |
| --- | --- |
| `jess/commands/imports/`, `jess/parsing/`; tables `imports`, `import_files`, `import_pieces` | taking the dump in, reading, comparing and deleting it. Nothing here calls a model |
| `jess/commands/importing/`; tables `import_parts`, `import_things`, `import_questions`, `import_makings` | [going through it](#going-through-it) in parts, with you |
| `jess/commands/from_apps/`, `jess/tools/import_apps.py`; table `import_apps` | [reading an app you connected](#from-a-connected-app) into a dump, and cleaning up there |
| `/api/imports` | all of them |

## Adding a dump

- **To a chat:** `POST /api/imports` names the chat, where the dump comes from (`source`, "Notion", as you call it) and
  its files, each with its size: an archive, or loose files, whose names may be paths. 1 GB and 50,000 files at most.
- **In pieces:** `PUT …/{id}/files/{number}?offset=` takes the next bytes of a file, 64 MB at most at once. How much is
  there is what the disk holds (`GET …/{id}/files`, `received`), so an upload that was cut goes on from it. A piece that
  doesn't start there is refused with 409 `wrong_offset` and `received`. An empty file needs none.
- **With the last piece** the job `imports.read` starts. States: `uploading`, `reading`, `ready`, `failed` with a code
  and a reason. A trigger writes the live event `imports`.

## Reading it

`reading.py`, one job at a time by a lease of ten minutes that it renews. The worker's loop (`jess/worker/imports.py`,
every minute) queues again one that was cut short, which starts from what you sent. After three tries it is given up.
All its pieces are written in one transaction.

1. **Unpacked** (`jess/parsing/unpacking.py`) by
   [the process that reads a document](sources.md#the-process-that-reads-a-document): it has the archive on its standard
   input, and sends the files out one after the other. An archive is a zip or a tar, gzipped or not, by its first bytes;
   a Word file, an OpenDocument file, a book or a program is a zip too, and stays whole. Archives in it are unpacked the
   same way, five deep, and their name is a folder in the path.
2. **Refused whole,** and why: more than 1 GB or 50,000 files in all, archives included (`too_much_inside`); a name that
   is absolute or has `..`, even if it came back in (`leads_outside`); a link or a device, wherever it leads
   (`not_a_file`). A damaged or protected archive is refused too, but one inside another is kept as a file that can't be
   read.
3. **On the disk** a file is `imports/<id>/files/<number>`: no name of the dump is ever a path. The worker checks again
   the names, counts and sizes the process gives (`jess/parsing/archives.py`).
4. **Listed** (`sifting.py`), all files in one such process, 60 seconds each.
   - A file is one piece; of a table, each row is: a `.csv` or `.tsv`, a JSON list of objects, the lists of objects in a
     JSON object (what else it holds is a piece of its own), or JSON lines.
   - A table over 50,000 rows is one piece, and 100,000 pieces are the most.
   - The id of a row is its column `id`, `uuid` or alike, when each row has another; a column `key` only when all it
     holds is like `HOME-12`, since it may hold secrets.
   - A JSON file with no table is one piece, read by its fields.
   - A file over 64 MB, or that can't be read, is a piece with `readable` false.

## Keys and passwords

`find_secrets` (`jess/parsing/secrets_in_text.py`, with what a name tells in `secret_names.py`), in the confined
process, so they never leave it:

- **What is taken out:**
  - the known formats, as in the [chat](chat.md);
  - a value named as a secret (`DB_PASSWORD=…`, to the end of its line; `"client_secret": "…"`), also with more after
    the word (`DB_PASSWORD_PROD`, `SECRET_KEY_BASE`), but not what is only about one (`TOKEN_URL`, `PASSWORD_FILE`);
  - a value whose name is in another field of its entry (`name: DB_PASSWORD`, then `value: …`), in text, JSON or a
    table;
  - a password in an address;
  - a `Bearer` header;
  - and, when it has a letter and a digit, what notes, commands and XML put after such a name (`**Password:** …`, on the
    next line, "the password is …", `--password …`, `<password>…`).
  - Not one that only says where the secret is (`${TOKEN}`, `os.environ['TOKEN']`), nor a count (`max_tokens=4096`), nor
    a string that only looks random: a dump is full of ids.
  - When in doubt, too much is taken out, as of a program's line `token = make(…)`.
- **By the name of its field or column** (`sifting.py`, `tables.py`): all that `password` holds in JSON, a CSV, a sheet,
  or a table in a document or in Markdown, however long. Under a bare `key`, what looks random. A table that is one
  piece tells each such column once.
- **What is stored:** for each, a name and a place ("GitHub", "line 12"), in the piece's `secrets`; `GET …/{id}/secrets`
  lists them all. Paths, ids and the name of the source are cleaned too: of names, only by the known formats, a password
  in an address and what follows a `:` or `=`, so that "Passwords 2026.csv" keeps its name. A piece's hash is of its
  text without them, so a new key alone changes nothing. A Word file's or a PDF's is of the whole file.
- **Left out:** a piece that holds nothing else, such as an `.env` of passwords or a private key, has no hash and is
  never asked about.
- **For a model,** `texts_of` (`content.py`) is the only way to the words of pieces, a table's file read once for all
  the rows asked for. `read_piece` is the same for one, for the API. They are read again from the dump without its
  secrets, as the type of file it was first read as (`media_type`), never by its stored name. One that couldn't be
  searched, such as a picture, has none. `GET …/pieces/{id}/file` is for you alone, and refused (409 `text_only`) for a
  file with a secret in it.
- **The [self-check](self-check.md#jess-doctor---security)** doesn't search `imports/` for keys: a dump may well hold
  some.

## Importing again

`comparing.py`: each piece beside the earlier ones of the same `source`, whatever its case, each as the last dump that
held it had it.

- **Matched** by its id, in its table or, for a page read [from an app](#from-a-connected-app), in that app; else by its
  path, unless both are pages with ids of their own; else by its hash for one that moved (`moved_from`). A row with no
  id is matched by its hash, then by its place among what is left. A table under a new name is the one it shares the
  most rows with.
- **`compared`** is `same`, `changed`, `new` or `refused` (you refused it, and it is the same). A decision is `kept`,
  `refused` or `left_out`, which is Jess's own, with its `reason`. What was decided is carried over until the content
  changes; what it became, always. An answer about an earlier dump is carried over to the later ones already read,
  unless they have an answer of their own, and Undo takes both back.
- **What it became** (`versions.py`): an item, by its last recorded change; a page of the brain, by its version; a
  source, by its content's hash; or a script, a skill or a routine, by what it holds. `became.changed_since` says that
  it is another now, or is gone.
- **Your answers** are written by the command `imports.decide`, or by `decide` in the change set that makes something of
  a piece. That is all the command layer records of these tables, so Undo takes it back.

## Going through it

However large the dump, each run reads one part of it, and you answer one part at a time
([features §4b](../spec/features/02-onboarding-and-capture.md)). Where it is stays in the rows, never in a run:
`imports.going` is `grouping`, `parts`, `paused`, `done` or `stopped`. The skill
[import](../../jess/skills/shipped/import/SKILL.md) tells a chat when to start it and what each kind of thing becomes; a
script gives the message that asks another assistant for a dump ([the library](scripts.md)).

- **Starting:** `POST /api/imports/{id}/going` with `do`: `start`, `pause`, `go_on` or `stop`, or the tool `import_go`
  of a chat. `import_look` tells the chat how far its imports are, in counts. Another import of the same source that is
  under way stops: this one is newer. With nothing new in it, it is `done` at once.
- **What moves it on** (`moving.py`): after each answer and each run, and every minute in the worker's loop, code looks
  at the rows and starts what can start, one run at a time. So a run that was cut is done again, for its part alone.
- **In the chat,** each run is shown as [work under way](chat.md#work-in-the-background), such as "Part 2 of 6". Only
  the grouping says something there; what a part came to is its card.

### Grouping

`group_run.py`, one run of an agent, tainted from the start. Its only tools are `import_list` and `import_read`, which
read the dump: no network, no effect, no write.

- **What it is given:** the tree, each line with a short name (`D3`, `F12`, `T1`, and `T1.3` for a row of a table of 40
  at most), the README, and the columns of each table with some rows. Tables with the same columns are shown once,
  together, and past 40 sorts of tables only the names of the columns. It reads more when names don't say enough. Only
  what is new or changed since the last import is there.
- **What it answers:** parts, each of one kind (`tasks`, `rules`, `notes`, or `work`: jobs, scripts and skills), what is
  left out with a reason, and a page on the whole import. A name nearer to a piece wins over its folder's. Code checks
  that every piece is somewhere, and asks once more with what is missing.
- **A table of tasks:** it says once what each column means, for one table, several, or all those of a folder. Code then
  reads every row by that (`columns.py`), so 300 rows take no more calls than 3.
- **Cut to size** (`grouping.py`): a part has 100 rows, or 40 files of 60 kB in all, at most. A part of `work` is a job
  with the scripts it runs and the skills it follows, whatever folders they are in, 120 kB at most. A larger one is cut
  in several, "Tasks (2 of 3)", but never between a task and the rows that are its steps, however many they are. A file
  kept as it is beside notes counts for no kB, and one that a note shows is on that note's card, over the 40. Tasks come
  first.
- **Then the chat says** what was found, in how many parts, and about what it costs. It goes on without waiting: pause
  or stop it when you like.

### A part

`part_run.py`, one run of the reader for each part: a model with [no tools and no grant](runs.md), whose only command
proposes.

- **It is given** the pieces of its part, the page, what you answered so far, and the tasks and projects you have that
  are near. For rules, your page "How to work with me" and the room left on it.
- **Checked for orders first** ([words from outside](outside-words.md)): what seems to give Jess orders is left out of
  the part, with that as its reason, and has a warning card of its own.
- **It ends with things and questions:** what each would become, with why. A text it says nothing of is asked about once
  more, and one with more in it than an answer holds is read again in halves. A file of over 400,000 characters, or with
  no words Jess can read, is left out with that as its reason.
- **A card holds 100 things and 10 questions.** A part that came to more is dealt on several (`dealing.py`), each a part
  of its own from then on, "Tasks (1 of 2)". A file on several cards is decided with the last of them: kept if anything
  of it was.
- **A task you have already** is found by its title, by code. One that is only close is asked of a model, and becomes a
  question when that can't tell; past the 10 questions, it is proposed as a new one, and its reason names yours. Said to
  be another, by you or the model, it is added whatever its title. Kept, it adds what yours lacks (date, repeat,
  priority, notes, labels, project, steps) and makes no second one: what yours has stays, and a paused one there doesn't
  pause yours. The card says that it only adds.

**At most 3 cards wait** (`imports.part`). With the third, no run starts; a part that was ready then is `prepared`, and
its card comes once there is room.

| You | What happens |
| --- | --- |
| answer a question, `POST /api/imports/questions/{id}/answer` with `option` | what the card proposes changes; to answer again, undo it |
| skip a thing or take it back, `PUT /api/imports/things/{id}/skipped` | Keep leaves it out, or not. One Jess left out itself (`left_out`) can be taken back too, when it says what it would become: a task done already, or one that looks like a test, but not one that came over before, as it would be made twice |
| **Keep**, the card's answer | all that is still proposed is made in one change, with one Undo |
| **Skip**, the card's answer | nothing of it is made; it isn't asked about again while it stays the same |

`GET /api/imports/{id}/parts` and `GET /api/imports/parts/{part_id}` give the parts, and the things and questions of
one. A part of a table says how it was read (`columns`: which column is the title, the date and so on). The card itself
has only counts beside it (`beside`, kind `import_part`), and its place among the parts gone through (`number` of `of`).
Each piece of an answered part ends `kept`, `refused` or `left_out`.

- **Tasks** (`keeping.py`): with their date, repeat, priority, labels, project and steps; paused ones as someday. In a
  project of that name, made when there is none, else in your first space. They are marked as from elsewhere for good.
- **Rules:** lines at the end of "How to work with me", within its size. A strict one is then offered as a scheduling
  rule, as when you write it yourself.
- **Jobs, scripts and skills:** [below](#jobs-scripts-and-skills).
- **Notes** become [pages of the brain](#notes).
- **Again:** a piece that changed updates all of that in the task it became, and pauses it or takes it up again. What
  the source has no more, such as a date or a label, stays, and so do the times you gave a repeat. A step that changed
  alone changes that step. If you changed that task in Jess meanwhile, the card shows both and proposes to leave yours.
  One you closed isn't brought back.

### Jobs, scripts and skills

Nothing of the old code runs, and none is copied: each is read, and written again from what it does.

- **A part is read in one call** (`work_run.py`), with the scripts, skills and routines you have, and what a routine
  shows by itself. For each thing it says what it does and what it becomes, with why, in plain words: code in them is
  refused. A text of over 100,000 characters is left out, with that as its reason.

| It becomes | When |
| --- | --- |
| nothing | Jess does it already, or nobody uses it any more |
| a script | code can do all of it |
| a skill | it needs judgment |
| a routine | a job that ran again and again, with its parts: scripts, skills, or a few words when it was only a request |
| a reminder | a job that was to run once. One whose time has passed is left out |

- **Keep** (`keeping_work.py`) adds the routine at once, off, with its time and its parts, and the reminder. A time Jess
  has no word for becomes the nearest, and the card says so. A name that is taken gets a number.
- **Then its scripts and skills are written** (`making.py`, `writing_run.py`), one at a time, those of a routine first.
  A model with [no tools and no grant](runs.md) gets what the card said, the old text, checked for orders and marked,
  and what the library has to build on; never your data, since what it writes may reach the web. Code refuses an answer
  that is mostly the old one's lines (`written.py`). A script passes [the checks](scripts.md#the-checks), a skill its
  example, and it is then [a change that waits](scripts.md#changes-that-wait), as anything from outside.
- **Your yes to the card was the yes to it,** so code then uses it (`imports.use_written`), once it is checked again.
  While the sandbox or the vault doesn't answer, or the library goes on changing, what was written is kept and its use
  is tried again every minute: you aren't asked. A service it wants to reach still [asks](scripts.md#services).
- **Until all of a routine's parts are in use,** it can't be tried or turned on (409 `part_not_ready`). Once they are,
  and no service waits for you, one card says so, once for the parts it has (`imports.routine_ready`, `made.py`): **Try
  it** runs it once, and what it gave comes with **Turn it on**, as for
  [any you asked for](routines.md#asked-for-in-a-chat).
- **After 3 tries** a card says what is missing, about the task and never about code (`imports.cant_make`,
  `making_cards.py`). **Leave it out** takes the part out of its routine, or the routine away when that was all of it.
  **Try again** starts over. A run that was cut, or that a failure or a spending limit stopped, isn't one of those
  tries: it is done again later, and the card comes only after 5 failures that cost something, or when trying again
  can't help.
- **Where each is,** `GET /api/imports/parts/{part_id}` says for each thing: `making` (`waiting`, `writing`, `written`,
  `made`, `failed`), and what is `missing`.
- **Undo of Keep** takes the routine back, and what isn't written yet isn't. A script or a skill already in use has an
  Undo of its own, in Activity.
- **Again:** a job, a script or a skill that didn't change isn't asked about. One that did changes what it became. If
  you changed that in Jess meanwhile, or removed the routine, the card proposes to leave it. A routine that gets a part
  that isn't in use yet goes off until you tried it.

### Notes

A part of notes ends as pages, whole and in your words (D178). `notes_run.py` reads them, `notes_said.py` checks what
the reader said, `keeping_notes.py` writes what you keep.

- **The reader says where each note goes:** a page of its own, one page with others, the page of a person, a company or
  a project, or left out, with why. It may add a short summary and links to pages that are there or in its answer. It is
  told the names of the pages there are, but for those someone else gave.
- **No word changes.** The text of a page is put together by code from the notes' very lines. A line that is missing,
  moved or made up is found, and asked for again once; then the notes come over as they are. A heading `Facts`, `Links`
  or `History` counts as any other line: it goes only when the page has that very line, or gets it with its list. A line
  left out is on the card, with why (`left_out`). A note over 40,000 characters, of which the reader sees the start
  alone, always comes over as it is.
- **A row of a table** is a note of lines `name: value`. The links in it are followed as any other's. A link to it works
  only by the name of its page, as rows have no path of their own.
- **Who wrote them** is a question code asks on each card (`authors.py`): you, or someone else.
  - "Some of each" asks again by folder, or note by note when they are all in one folder; it isn't offered for more than
    10 notes in one folder, nor for the rows of one table.
  - A note is yours only by that answer (`import_questions.written_pieces`), which no run can give; one of several notes
    is yours when all of them are. Until you answer, and for anything else, each fact is `claimed by` the source, and a
    line says the same of the rest of the page: `From Old notes (claimed by Old notes, 2026-12-31)`.
  - Delete it, and confirm the facts, to make the page yours.
- **Never yours, whatever you answer:** a note that says at its top which web page it is from (`notes_files.py`),
  claimed by that site, and one that seemed to give orders, whole or by the start the reader sees, and that you let Jess
  read. Each has a page of its own. One you didn't let it read is left out.
- **A page that is there,** by its name or from an earlier import, gets what is new at its end, and its facts and links
  in their lists. None of its lines changes. A paragraph, a list or a code block with anything new in it is added whole,
  so that it still reads as it did; of a later version of a note, only the new lines of a paragraph or a list are. What
  the note has between its two lines `---` goes in a code block. The card says which page it is (`page`). When several
  people have the name, the note becomes a page in `notes/`.
- **The core facts:** each line proposed is a thing of its own that starts skipped, so Keep adds only those you took.
  They fit the room there is.
- **Links:** `[[Marta]]`, and `[her](people/Marta.md)` as some apps write them, lead to the page their note became,
  whatever its name: the words shown stay. The second form leads nowhere in the brain, so it always becomes
  `[[Marta|her]]`; in a table, the words go beside the link. A link to a note of a later part starts to work once that
  is kept (`links.py`): each kept note records the lines it added that wait for one (`import_things.waiting_lines`), and
  only those change, never a line you had. Those in a code block are left alone.
- **Pictures and files,** PDFs included, go with the first note that shows them, whatever folder they were in. Kept,
  each is a [source](sources.md), read as any you add, and linked under `Links`. One with a key in it, or too large, is
  left out.
- **Keep** writes the pages in one commit, so the search index follows once, and one Undo puts the brain back byte for
  byte. The sources stay, as any file you added.
- **Again:** a note that changed adds its new lines to its page. One whose page you deleted is proposed as skipped.

### When it stops

- **A failure or a spending limit** is noted on the part, or on the import while grouping, with why. That part alone is
  tried again, later each time. After 5 failures that cost something, or when trying again can't help, it pauses and
  waits for you.
- **Pause:** the run at work ends, and nothing starts after it. **Stop** is for good: the run is cut and the open cards
  close. What you kept stays, and its scripts and skills are still written. Once every part is answered there is nothing
  to pause or stop: both are refused, also while those are written.
- **An undo** of an answer brings its card back, even as a fourth.
- **At the end,** once every part is answered, and if you kept any, a card (`imports.cleanup`) offers a task to clean up
  where it came from: what came over and from where, the old job of each routine, to stop there once Jess runs it, and a
  message to paste there. It is asked once for an import. When it came from an app that has an action, the task says
  that Jess [can do it](#cleaning-up-there). While the task is open, each routine you turn on adds its old job to its
  notes, once.

## From a connected app

What is in [a service you connected](services.md) is brought over without an export, and with no code for any service.

- **In a chat:** `import_look` lists the apps you connected that have a tool that reads, and `import_from_app` starts
  one, following the skill `import`: all of it, or the part you asked for. That part must be words you wrote in the chat
  (`find_said`): a script is written by them. The import has the state `fetching`, and one app is read by one import at
  a time. It keeps the `source` name of that app's earlier imports, also when you renamed the connection since, so it is
  compared with them.
- **The script** (`writing.py`) is `import_of_<service>_<8 hex digits>` in [the script library](scripts.md), one for
  each part you ask for, used again the next time.
  - A run with no tool writes it, as it does [a reader](sources.md): it gets the prompt
    [write-importer.md](../../jess/agents/prompts/write-importer.md), the app's reading tools as you accepted them, your
    words, and how the answers of those that need no argument are built (`shapes.py`): the fields' names and their
    kinds, never a value. So it isn't tainted, and the script is kept without a question.
  - What went wrong is told to it by code alone: the error's kind, the line of the script, the codes of what Jess
    refused, and counts.
- **The run that reads** (`fetch_run.py`, `running.py`) is tainted from its start and asks no model anything. Its script
  runs in the sandbox with no network and four tools, and one that declares anything else never runs:
  - `import_app_read`: a tool of that one app that you accepted as reading. An action is refused here as unknown, and
    `secrets` lets none out without a yes.
  - `import_app_keep`: what was read, what couldn't be and why, how many the app says there are, and where to go on
    from.
  - `import_app_where`: that place, and which ids are there already.
  - `import_app_save`: an attachment or a long text, kept whole without passing through the script.
  `tool_calls` says that the last three were called, never with what: it is the app's content.
- **On the disk** (`kept.py`): two files that only grow in `imports/<id>/fetched/`. A run cut at any moment loses one
  call at most. Another version of the script starts from nothing.
- **Going on** (`moving.py`): a run cut with its process, an app that is down, or 25 minutes of reading are taken up
  where they were. An app that answers 429, or says that it gets too many requests, is left alone as long as it asks, up
  to a minute, three times; then the import goes on later. After 8 tries that brought nothing (one while
  [all its models rest](models.md#models-and-costs) isn't counted) it pauses and says why in
  the chat. `import_go` pauses it, goes on or stops it; stopped, what was read is deleted.
- **Complete, or said** (`telling.py`): the chat says how many of each kind came beside what the app counts, and what
  couldn't be read, by its id. When a new script ended with fewer than the app counts, it is mended once first; when it
  can't be, what it read is kept and the difference said.
- **Then** each kind becomes a table (`tasks.json`) or a folder of pages in `added/`, read as any dump. A page is known
  by its id in the app, whatever its name, so the next import tells what is new or changed. Going through it starts by
  itself. When it can't be read after all, as when it holds too many things, the chat says why.

### Cleaning up there

`import_clean_up` (`cleaning_asked.py`, and `cleaning.py` once you say yes) archives or deletes in the app what came
over, with an action of it that you turned on. It is refused until every part Jess goes through is answered, and takes
only the pieces you kept, that became something still in Jess, and that it didn't clean up before
(`import_pieces.cleaned_at`).

It is one [effect](effects.md) for all of them, `imports.clean_up_app`: one card says the action, how many and what each
is, 500 at most, whatever your trust rules say.

- Its grant holds each use of the action, and `secrets` lets each out once.
- A piece you no longer have when its turn comes is left alone. After 3 refusals in a row it stops, and at once when the
  service fails or its answer doesn't come: the effect is then `uncertain`. Each time the chat says for how many it was
  done, whether one more may have been, and how many were left, and you can ask for the rest.
- When nothing is left there, the task to clean up is done.

## Deleting it

- **When** (`deleting.py`): 30 days after the last answer, once no piece waits for one, or after you stopped going
  through it; at once with `DELETE …/{id}/dump`; at once too for one that failed; and 30 days after it was started for
  one never sent whole, or whose app was never read to its end. The rows stay.
- **How:** the job `imports.delete` deletes the folder, then writes `deleted_at`. The loop queues it again until that is
  there.
- **In no backup** and no snapshot. After going back to a time or a restore, an import whose folder isn't there says
  `dump: missing` and `file_missing`, and asks for the file again: added under the same source, its pieces are told as
  the same. A cut upload starts again from the beginning.
- **A folder with no import,** as after going back, is deleted after 30 days.

## Tests

`tests/test_imports.py` (a cut upload, importing again, deleting, a job cut short, a missing folder),
`tests/test_imports_secrets.py` (keys in no table, log or answer), `tests/test_unpacking.py` (each way an archive could
get out or never end, and a process taken over), `tests/test_secrets_in_text.py`, and `tests/test_compose.py` (no other
container mounts it).

- Going through it: `tests/test_importing*.py` (the parts, the cards, a cut run, an answer the next part reads, one
  Undo, and what a file that gives orders can't do).
- Jobs, scripts and skills: `tests/test_importing_work.py` (a routine off until tried, one that can't be made, a
  reminder, importing again, the cleanup), and `tests/test_importing_work_security.py` (no old file run or copied,
  orders in one, what the writer may do).
- Notes: `tests/test_importing_notes.py` (a vault of 60, whether a chat that finds a note is tainted, links across
  parts, one Undo) and `tests/test_import_notes_words.py` (the check on the words, what is added to a page, clippings,
  and that no run says whose words they are).
- `tests/import_desk.py` has the desk, `tests/importing_desk.py` the one with a model that groups and reads, and
  `tests/importing_work_desk.py` the one that writes too.
- From an app: `tests/test_import_from_apps.py` (two invented apps of 300 pieces, stopped halfway, a second import,
  limits, counts), `tests/test_import_from_apps_security.py` (no action while reading, no word of the app in a prompt or
  a record) and `tests/test_import_from_apps_cleanup.py`, with the apps of `tests/invented_apps.py`.
