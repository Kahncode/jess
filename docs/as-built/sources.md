# Sources

The files you add, the threads of emails you ask about and the notes of your meetings: kept or linked, gone through by
topic, and found again by what they say ([features §5b](../spec/features/02-onboarding-and-capture.md),
[tech §2.9](../spec/technical/02-data.md); D149, D152, D188; migrations 0074, 0076 and 0088). `jess/commands/sources/`,
`jess/commands/going_through/`, `jess/commands/readers/`, `jess/parsing/`, `/api/sources`, tables `sources`,
`source_segments`, `source_reviews` and `source_links`. Part of the [backend](backend.md). Their screens:
[front end](web-chats.md#a-source).

## Adding a file

- **The way in** is the [captures'](captures.md): `POST /api/captures/{id}/file?source=file&name=…`, with the file as
  the body. Any kind is taken, up to `sources.max_file_mb` (64 MB unless your settings say otherwise, 200 at most). The
  capture is `sorted` at once, with the source's `source_id`.
- **Kept once:** the file is in the folder `sources.root` names (`/srv/jess/sources`), under the SHA-256 of its content.
  The same content again, whatever its name, is the source already there. If its file was lost, it comes back, and is
  read if it couldn't be.
- **Kept by a run:** a file that [code made for a task](workspaces.md#the-tools) is added in the same way, by the tool
  `files_keep`, and linked to the task in `kept_files`. Activity says that Jess kept it.
- **What it is** comes from its first bytes (`jess/parsing/kinds.py`), never from its name or the type the device says.
- **States:** `waiting`, `failed` with a code, a reason and the next try, `to_check` for orders, `ready` to be found,
  and `unreadable`: a kind that no [reader](#any-other-kind) could be written for, which is kept and can be downloaded.
- **Live:** the command layer doesn't record the table, as undoing a deletion couldn't bring the file back. A trigger of
  its own writes the event `sources`.

## From file to text

The job `sources.read` (`queueing.py`) copies the file to the backups, then starts a [run](runs.md) of the kind `model`,
`sources.read_run` (`reading_run.py`), tainted from the start and with no tools. A file is read by one run at a time,
and one cut short is taken over ten minutes later.

| Kind | Read by |
| --- | --- |
| PDF | pypdf. A page with no text is drawn by PDFium, then goes to the model for `vision` |
| Word, PowerPoint | the standard library's XML reader; pictures inside go to `vision` |
| Excel | openpyxl |
| Plain text, HTML, CSV | the standard library |
| Saved email (`.eml`) | the standard library, with its attachments, emails in emails three deep. An attachment that can't be read is a line that says so; a recording in it isn't read |
| Picture | the model for `vision`, up to 20 MB |
| Recording | the model for speech, in pieces, as [captures](captures.md#from-recording-to-text) are |
| Any other | [a script Jess wrote for the kind](#any-other-kind) |

- **What a model wrote down** is stored picture by picture, so another try pays for the rest only.
- **Failures** that may pass, such as a model out of reach, are tried again with the backoff of runs, then every hour. A
  damaged, protected or too large file waits for `POST /api/sources/{id}/try`.
- **Passages** (`passages.py`): the text is cut in segments of 1,500 characters at most, at the end of a paragraph, a
  line or a sentence when there is one, each with where it is ("Page 3") and the characters it spans. The text is in the
  database only.
- **Checked for orders** before it can be found, by [the gate](outside-words.md), with exactly the texts the tools
  quote, so finding a passage costs no call. A file that seems to give Jess orders raises a card, and what gives them is
  held back until you answer it.

## The process that reads a document

`jess/parsing/`: `parse(path)` starts `python` on `child.py`, which gets the file's bytes on its standard input and
answers with text, or a typed failure, on its standard output. PyAV decodes recordings in the worker itself, as it does
the captures'.

- **It can reach nothing** (`confine.py`): its environment is empty, and before it looks at what the file holds, a
  seccomp filter leaves it only the system calls that parsing needs. It can open no file, no socket and no process. It
  unpacks and searches [what you import](imports.md#reading-it) too, with limits of their own. Where the filter can't be
  set, nothing is read (`cant_confine`): there is no way round.
- **Limits:** 60 seconds, 640 MB of memory, 64 MB of output, 200 MB unpacked with what is inside counted together
  (`budget.py`), 10,000 entries in an archive, 500 pages or slides, 50 pictures, 2 million characters, and two files at
  once. Over one, the process is stopped, the source says which, and the worker goes on.
- **`python -m jess confined [PATH…]`** tries, from inside such a process, to connect, to list a folder, to start a
  program, to read its parent's environment and to open each path given. It prints what it tried as JSON, and exits 1 if
  anything got through. CI runs it in the production image, in the worker's container, on the database's password, a
  file of `sources/` and the network. The [self-check](self-check.md#jess-doctor---security) runs it there too, on two
  of the worker's own secrets.

## Any other kind

`jess/commands/readers/`. A kind Jess doesn't read by itself, such as a book in EPUB or an OpenDocument file, has its
reader: a script of [the library](scripts.md), written once and used for every file of the kind (D149, D188).

- **Which reader** (`kinds.py`): its name says what it reads, `reader_of_<start>__<ending>`. The start is what the file
  says it is, when that is a kind there is, else its first four bytes. The ending is its name's, 8 letters and digits at
  most. A file with no reader of its own is tried with up to three others: those for the same ending, then for the same
  start, unless that is one many kinds share, as a zip. When none of them reads it, its own is written.
- **How the file is built** (`jess/parsing/shapes.py`) is worked out by the process above: its size, its first four
  bytes, and either how many files of an archive end with what, or where a binary file holds texts, zeros, zlib streams
  and lengths. It has numbers, and names of closed lists that the worker checks again, so no word of the file.
- **The run that writes one** (`writing.py`, on `jess/commands/library/writing_alone.py`, which also writes the script
  that [reads an app](imports.md#from-a-connected-app)): of the kind `model`, under the run that reads the file, with no
  tool. It gets the kind and how the file is built, and what `library/shared/` offers, never the file's words. So it
  isn't tainted, though the run above it is, and the reader is kept without a question, as a change Activity shows. The
  model is the one for `research`.
- **Three tries.** Each is one script with its tests, which goes through [the library's checks](scripts.md#the-checks),
  then reads the file. Only one that does is kept. The next try gets what the checks said, or of a failure on the file
  the limit it met, or the kind of the error and the line of the script (`running.py`): never the error's words, which
  may be the file's. After three, the file is `unreadable`.
- **It may use a package,** and declares nothing else: one with a tool, a host or a key isn't run.
- **A run of a reader** is in the sandbox, without network, with the file and the library alone: 60 seconds, 640 MB of
  memory, 200 MB of files beside what it is given (512 MB in all), 2 million characters, 10,000 parts. It is a row of
  `runs`, as [any script's](scripts.md#a-run-of-a-script), without the file's words. What it gives goes on as any text:
  in passages, checked for orders, gone through.
- **A file its own reader fails on** says so (`reader_failed`, or the limit it met), and waits for
  `POST /api/sources/{id}/try`. The reader stays as it is, since the file may be damaged, or made for that.
- **A reader Jess never writes over:** one you wrote by hand that never passed its checks, or one limited to another
  space. A file of its kind fails with `reader_failed` too.
- **One is written at a time,** so two files of a new kind have one written.
- **Not for** what is attached to an email or in [an import](imports.md): those say that the file can't be read.

## Going through it

One messy thread or document about several things becomes updates to what you have, on one card.
`jess/commands/going_through/`.

- **What starts it** (`starting.py`): the label "Jess" on a thread; a chat, with the tool `sources_go_through`, for a
  file, a thread or an email; a file just read, once; a [routine](routines.md#a-routine-and-its-parts) that goes through
  your new mail or documents; your yes to the card `Go through "…" for you?` (`sources.offer`, `offering.py`), which the
  [sorting of mail](mail-sorting.md) raises for a thread it says is about several matters; and
  `POST /api/sources/{id}/go-through`.
  - A no to that card holds until the thread has a new email.
  - The label is followed: each new email is gone through while the thread has it, and no more once you take it off.
  - A thread asked for again while it is under way, as when an email comes meanwhile, goes again once that ends.
- **A thread is a source** of kind `thread`, only linked: its ids and its subject. Its text is read live from the
  mailbox and goes to no table and no log. A segment of it keeps the email it is in, the characters it spans there, the
  hash of the words, and as its text the excerpt alone. Attachments are read by
  [the process that reads documents](#the-process-that-reads-a-document) and not kept: 5 documents an email, no picture,
  sound or invitation. Its source stays when you remove the account.
- **The notes of a meeting** are a source of kind `meeting`, copied or only linked, and Jess finds them by itself:
  [after a meeting](after-meetings.md). Of linked ones, `read_source` reads the text where it is each time
  (`going_through/meeting_text.py`), and `linked` on the source says so. Only the excerpts are kept of them, as of a
  thread.
- **The run** `sources.go_run` (`through_run.py`) is the reader: of the kind `model`, tainted from the start, with no
  tools. Every passage is checked for orders first, and one that gives some is left out. When all of them do, nothing is
  taken (`held_back`). Over 400,000 characters, it isn't gone through (`too_long`).
- **Three typed steps** (`steps.py`, `topics.py`), 40,000 characters at a time, by the model for `classifier`: split it
  into topics, each with its first and last sentence and an excerpt; say what each is (`nothing`, `fact`, `your_task`,
  `you_promised`, `they_promised`, `offer`, `reference`); match each to a task, a project and a person of the lists code
  gives, by short names.
- **Code checks the places** (`places.py`): an excerpt that isn't in the text, word for word, is dropped with its topic.
  An answer with a name that wasn't given is asked for once more, then refused.
- **A document's passages are cut again** so that none holds words of two topics (`cutting.py`). Only a sentence about
  both stays whole, and it then belongs to neither project.
- **One card for each source:** what is found goes on the card of the source's [capture](captures.md#from-outside), by
  the command `sources.propose` (`proposing.py`). A thread's is the one its emails' tasks were proposed on, so there is
  never a second card. `GET /api/captures/{id}/review` gives each thing with its project, its excerpt and the link to
  its passage; those with nothing to do are `nothing`.
- **The thread on its card:** how many emails it has, and when the first and the last came. The run notes them in
  `source_reviews` from the thread as it read it, since the table `emails` may not hold its older ones, and the card
  gives them (`CaptureBeside.read`). A file has none.
- **Part of it:** the yes of `captures.proposals` takes `left_out`, the things you skipped, and
  `POST /api/captures/{id}/accept` takes `skipped_ids`. Both are one change set with what is kept.
- **Nothing is added before your yes,** but the kinds you allowed from that source
  ([adding without asking](captures.md#adding-without-asking)): news of a task and facts are kinds of their own
  (`update`, `fact`), files a source of their own. What Jess could do itself is no task to keep: it is
  [offered as work](work-offers.md) (outcome `offered`), on a card of its own, which Keep doesn't touch. It becomes a
  task of yours once you say yes, or that you'll do it yourself.
- **What Keep does,** in one change set that one undo takes back:

  | Found | Becomes |
  | --- | --- |
  | news of a task you have | its due day and what else is a field of it. None of the words go into it: the link has them. It stays in its project |
  | something for you to do, or that you promised | a task marked as from outside, in the project it matches, else in the one you added the file with, else in a new one it names |
  | someone's promise | waiting on them, with a nudge the day after it was promised for. The task it is about waits, if you have it |
  | a fact | a line on the page of the person, else of the project, else a new note, as claimed by who said it (`captures/sourced.py`) |

  Each is linked to its passage in `source_links`, with the excerpt.
- **Again on the same thread,** only the emails it has since are read, without the lines they quote. Notes of a meeting
  that are only linked are read again whole, and nothing is taken when their text is the same. A document, and notes
  that are copied, are gone through once.
- **Failures** are in `source_reviews`, with why. Those that may pass are tried again with the backoff of runs. No
  command writes the table; a trigger writes its live events.

## Finding it again

- **`search_sources`** also asks each mailbox's own search (`going_through/live.py`), reads the first three threads it
  finds live, and gives the passages that hold the words, with the link to the thread in Gmail. A mailbox that doesn't
  answer is counted, and the rest is still given.
- **In the files** (`search.py`): PostgreSQL's full text over the passages, as they are and stemmed in English, French,
  German, Spanish, Italian, Portuguese and Dutch, since nothing says which language a file is in. Those with every word
  come first, then those with some. The excerpts kept of a thread are given with the position 0, as `read_source` counts
  the passages of the live thread. It also gives the files whose name has the words, with their state.
- **`read_source`**: ten passages from a position, of a file, or of a thread read live, its emails first and then their
  attachments. Nothing of a file is given before it is checked.
- **Links:** each passage of a file has its own, `/sources/{id}?passage=N`; a thread's is its page in Gmail, and that of
  linked notes their file's page in Drive. Linked notes in a connected service have no page there, so theirs is the
  source's in Jess.
- **Taint:** all of it is [someone else's words](outside-words.md), so either tool taints the run, and each passage read
  is in `run_sources` (kind `source`), by its segment. A thread's passage is a segment when its words are still those of
  a topic found before, by their hash; any other is the thread's (kind `thread`). Linked notes that `read_source` gives
  count as read whole, with no segment.
- **Confidentiality** (`jess/commands/effects/file_sources.py`) goes by topic: see
  [effects](effects.md#files-you-added).

## The API

`GET /api/sources` lists the files and the notes that are copied, the newest first, and nothing that is only linked;
`GET …/{id}` gives one with 100 passages from `position` and where its going through is (`going_through`, with the
capture its card is of); `POST …/{id}/go-through` starts that; `GET …/{id}/file` downloads it; `POST …/{id}/try` reads
it now; `DELETE …/{id}` deletes it.

- **A download can't run in Jess's address:** whatever it is, it is sent as `application/octet-stream`, to be saved,
  with `nosniff` and a policy that lets nothing in it run.
- **Deleting** (`sources.delete`) is yours alone and never undone. The row, its passages and its links go at once, then
  the job `sources.tidy` deletes the file. Activity shows it. The backups keep their copy, as below.
- **From an item:** `GET /api/items/{id}/sources` gives the passages it came from or was changed by, each with its
  excerpt and its link. A thread's `link`, on the source too, is its page in Gmail; none once its account is removed.

## Backups

- **A copy of each file** is in `backups/sources/`, made as soon as it is added, or by the
  [nightly backup](backups.md#local-backups) for one that was missed, and goes to your bucket with the rest. The night
  fails, and says so, when a file is missing, is damaged and has no copy, or can't be copied.
- **After going back to a time, or a restore,** the rows come back with the database. When the worker starts, each file
  a row names that isn't in `sources/` comes back from its copy, once its hash is checked. The [host tools](updater.md)
  fetch from the bucket those that aren't on the server.
- **A copy no source needs** is deleted from the server after 15 days: any of the last 7 days can be gone back to, and
  that undone for 7 days more. The one in the bucket stays, and the size watch never proposes it.

## Tests

- `tests/test_sources.py` (adding, reading, deleting, downloads, backups)
- `tests/test_source_tools.py` (finding, taint, orders held back)
- `tests/test_going_through.py` (one card, undo, a made-up excerpt, a thread that grew, text never stored, nothing
  before a yes)
- `tests/test_going_through_kept.py` (skipping some, one undo, the way back from a task)
- `tests/test_source_topics.py` (whom each topic may go to, a thread found and read live)
- `tests/test_source_places.py`
- `tests/test_confidentiality.py`
- `tests/test_parsing.py` (each kind, a name that lies, zip bombs, a parser that hangs or takes too much memory)
- `tests/test_parsing_confined.py` (what the process can't reach).

- `tests/test_readers.py` (a new kind read by a script written once, with the real checks; a file with orders, whose
  words never reach the run that writes; a reader that never ends or fills the disk; one that fails on a file; the shape
  of a file).
- `tests/file_samples.py` makes the files.
