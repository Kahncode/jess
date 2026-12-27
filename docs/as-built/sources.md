# Sources

The files you add, kept, read when Jess can, and found again by what they say ([features §5b](../spec/features/02-onboarding-and-capture.md), [tech §2.9](../spec/technical/02-data.md); D149, D152; migration 0073). `jess/commands/sources/`, `jess/parsing/`, `/api/sources`, tables `sources`, `source_segments` and `source_links`. Part of the [backend](backend.md). They have no screen yet, and nothing splits them by topic: `source_links`, and a segment's summary, class, project and person, are empty.

## Adding a file

- **The way in** is the [captures'](captures.md): `POST /api/captures/{id}/file?source=file&name=…`, with the file as the body. Any kind is taken, up to `sources.max_file_mb` (64 MB unless your settings say otherwise, 200 at most). The capture is `sorted` at once, with the source's `source_id`.
- **Kept once:** the file is in the folder `sources.root` names (`/srv/jess/sources`), under the SHA-256 of its content. The same content again, whatever its name, is the source already there. If its file was lost, it comes back, and is read if it couldn't be.
- **What it is** comes from its first bytes (`jess/parsing/kinds.py`), never from its name or the type the device says.
- **States:** `waiting`, `failed` with a code, a reason and the next try, `to_check` for orders, `ready` to be found, and `unreadable`: a kind Jess can't read yet, which is kept and can be downloaded.
- **Live:** the command layer doesn't record the table, as undoing a deletion couldn't bring the file back. A trigger of its own writes the event `sources`.

## From file to text

The job `sources.read` (`queueing.py`) copies the file to the backups, then starts a [run](runs.md) of the kind `model`, `sources.read_run` (`reading_run.py`), tainted from the start and with no tools. A file is read by one run at a time, and one cut short is taken over ten minutes later.

| Kind | Read by |
| --- | --- |
| PDF | pypdf. A page with no text is drawn by PDFium, then goes to the model for `vision` |
| Word, PowerPoint | the standard library's XML reader; pictures inside go to `vision` |
| Excel | openpyxl |
| Plain text, HTML, CSV | the standard library |
| Saved email (`.eml`) | the standard library, with its attachments, emails in emails three deep. An attachment that can't be read is a line that says so; a recording in it isn't read |
| Picture | the model for `vision`, up to 20 MB |
| Recording | the model for speech, in pieces, as [captures](captures.md#from-recording-to-text) are |

- **What a model wrote down** is stored picture by picture, so another try pays for the rest only.
- **Failures** that may pass, such as a model out of reach, are tried again with the backoff of runs, then every hour. A damaged, protected or too large file waits for `POST /api/sources/{id}/try`.
- **Passages** (`passages.py`): the text is cut in segments of 1,500 characters at most, at the end of a paragraph, a line or a sentence when there is one, each with where it is ("Page 3") and the characters it spans. The text is in the database only.
- **Checked for orders** before it can be found, by [the gate](outside-words.md), with exactly the texts the tools quote, so finding a passage costs no call. A file that seems to give Jess orders raises a card, and what gives them is held back until you answer it.

## The process that reads a document

`jess/parsing/`: `parse(path)` starts `python` on `child.py`, which gets the file's bytes on its standard input and answers with text, or a typed failure, on its standard output. PyAV decodes recordings in the worker itself, as it does the captures'.

- **It can reach nothing** (`confine.py`): its environment is empty, and before it looks at what the file holds, a seccomp filter leaves it only the system calls that parsing needs. It can open no file, no socket and no process. Where the filter can't be set, nothing is read (`cant_confine`): there is no way round.
- **Limits:** 60 seconds, 640 MB of memory, 64 MB of output, 200 MB unpacked with what is inside counted together (`budget.py`), 10,000 entries in an archive, 500 pages or slides, 50 pictures, 2 million characters, and two files at once. Over one, the process is stopped, the source says which, and the worker goes on.
- **`python -m jess confined [PATH…]`** tries, from inside such a process, to connect, to list a folder, to start a program, to read its parent's environment and to open each path given. It prints what it tried as JSON, and exits 1 if anything got through. CI runs it in the production image, in the worker's container, on the database's password, a file of `sources/` and the network.

## Finding it again

- **`search_sources`** (`search.py`): PostgreSQL's full text over the passages, as they are and stemmed in English, French, German, Spanish, Italian, Portuguese and Dutch, since nothing says which language a file is in. Those with every word come first, then those with some. It also gives the files whose name has the words, with their state.
- **`read_source`**: ten passages from a position. Nothing of a file is given before it is checked.
- **Links:** each passage has its own, `/sources/{id}?passage=N`.
- **Taint:** all of it is [someone else's words](outside-words.md), so either tool taints the run, and each passage read is in `run_sources` (kind `source`), by its segment.
- **Confidentiality** (`jess/commands/effects/file_sources.py`): a text for someone else, by a run that had read a file, is a [warning](effects.md#confidentiality) with the file's name, unless your own message names it.

## The API

`GET /api/sources` lists them, the newest first; `GET …/{id}` gives one with 100 passages from `position`; `GET …/{id}/file` downloads it; `POST …/{id}/try` reads it now; `DELETE …/{id}` deletes it.

- **A download can't run in Jess's address:** whatever it is, it is sent as `application/octet-stream`, to be saved, with `nosniff` and a policy that lets nothing in it run.
- **Deleting** (`sources.delete`) is yours alone and never undone. The row, its passages and its links go at once, then the job `sources.tidy` deletes the file. Activity shows it. The backups keep their copy, as below.

## Backups

- **A copy of each file** is in `backups/sources/`, made as soon as it is added, or by the [nightly backup](backend.md#local-backups) for one that was missed, and goes to your bucket with the rest. The night fails, and says so, when a file is missing, is damaged and has no copy, or can't be copied.
- **After going back to a time, or a restore,** the rows come back with the database. When the worker starts, each file a row names that isn't in `sources/` comes back from its copy, once its hash is checked. The [host tools](updater.md) fetch from the bucket those that aren't on the server.
- **A copy no source needs** is deleted from the server after 15 days: any of the last 7 days can be gone back to, and that undone for 7 days more. The one in the bucket stays, and the size watch never proposes it.

## Tests

`tests/test_sources.py` (adding, reading, deleting, downloads, backups), `tests/test_source_tools.py` (finding, taint, orders held back), `tests/test_confidentiality.py`, `tests/test_parsing.py` (each kind, a name that lies, zip bombs, a parser that hangs or takes too much memory), `tests/test_parsing_confined.py` (what the process can't reach). `tests/file_samples.py` makes the files.
