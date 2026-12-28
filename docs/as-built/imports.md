# Imports

What you bring from another assistant or app: a dump of any structure, taken in safely, with each thing in it known and what became of it remembered once the dump is gone ([tech §4.8](../spec/technical/04-ai.md); D152, D177; migration 0091). `jess/commands/imports/`, `jess/parsing/`, `/api/imports`, tables `imports`, `import_files` and `import_pieces`. Part of the [backend](backend.md). Nothing here calls a model, and grouping and proposing the pieces isn't built yet, nor any screen.

## Adding a dump

- **To a chat:** `POST /api/imports` names the chat, where the dump comes from (`source`, "Notion", as you call it) and its files, each with its size: an archive, or loose files, whose names may be paths. 1 GB and 50,000 files at most.
- **In pieces:** `PUT …/{id}/files/{number}?offset=` takes the next bytes of a file, 64 MB at most at once. How much is there is what the disk holds (`GET …/{id}/files`, `received`), so an upload that was cut goes on from it. A piece that doesn't start there is refused with 409 `wrong_offset` and `received`. An empty file needs none.
- **With the last piece** the job `imports.read` starts. States: `uploading`, `reading`, `ready`, `failed` with a code and a reason. A trigger writes the live event `imports`.

## Reading it

`reading.py`, one job at a time by a lease of ten minutes that it renews. The worker's loop (`jess/worker/imports.py`, every minute) queues again one that was cut short, which starts from what you sent. After three tries it is given up. All its pieces are written in one transaction.

1. **Unpacked** (`jess/parsing/unpacking.py`) by [the process that reads a document](sources.md#the-process-that-reads-a-document): it has the archive on its standard input, and sends the files out one after the other. An archive is a zip or a tar, gzipped or not, by its first bytes; a Word file, an OpenDocument file, a book or a program is a zip too, and stays whole. Archives in it are unpacked the same way, five deep, and their name is a folder in the path.
2. **Refused whole,** and why: more than 1 GB or 50,000 files in all, archives included (`too_much_inside`); a name that is absolute or has `..`, even if it came back in (`leads_outside`); a link or a device, wherever it leads (`not_a_file`). A damaged or protected archive is refused too, but one inside another is kept as a file that can't be read.
3. **On the disk** a file is `imports/<id>/files/<number>`: no name of the dump is ever a path. The worker checks again the names, counts and sizes the process gives (`jess/parsing/archives.py`).
4. **Listed** (`sifting.py`), all files in one such process, 60 seconds each. A file is one piece; of a table, each row is: a `.csv` or `.tsv`, a JSON list of objects, the lists of objects in a JSON object (what else it holds is a piece of its own), or JSON lines. A table over 50,000 rows is one piece, and 100,000 pieces are the most. The id of a row is its column `id`, `uuid` or alike, when each row has another; a column `key` only when all it holds is like `HOME-12`, since it may hold secrets. A JSON file with no table is one piece, read by its fields. A file over 64 MB, or that can't be read, is a piece with `readable` false.

## Keys and passwords

`find_secrets` (`jess/parsing/secrets_in_text.py`, with what a name tells in `secret_names.py`), in the confined process, so they never leave it:

- **What is taken out:** the known formats, as in the [chat](chat.md); a value named as a secret (`DB_PASSWORD=…`, to the end of its line; `"client_secret": "…"`), also with more after the word (`DB_PASSWORD_PROD`, `SECRET_KEY_BASE`), but not what is only about one (`TOKEN_URL`, `PASSWORD_FILE`); a value whose name is in another field of its entry (`name: DB_PASSWORD`, then `value: …`), in text, JSON or a table; a password in an address; a `Bearer` header; and, when it has a letter and a digit, what notes, commands and XML put after such a name (`**Password:** …`, on the next line, "the password is …", `--password …`, `<password>…`). Not one that only says where the secret is (`${TOKEN}`, `os.environ['TOKEN']`), nor a count (`max_tokens=4096`), nor a string that only looks random: a dump is full of ids. When in doubt, too much is taken out, as of a program's line `token = make(…)`.
- **By the name of its field or column** (`sifting.py`, `tables.py`): all that `password` holds in JSON, a CSV, a sheet, or a table in a document or in Markdown, however long. Under a bare `key`, what looks random. A table that is one piece tells each such column once.
- **What is stored:** for each, a name and a place ("GitHub", "line 12"), in the piece's `secrets`; `GET …/{id}/secrets` lists them all. Paths, ids and the name of the source are cleaned too: of names, only by the known formats, a password in an address and what follows a `:` or `=`, so that "Passwords 2026.csv" keeps its name. A piece's hash is of its text without them, so a new key alone changes nothing. A Word file's or a PDF's is of the whole file.
- **Left out:** a piece that holds nothing else, such as an `.env` of passwords or a private key, has no hash and is never asked about.
- **For a model,** `read_piece` (`content.py`) is the only way to a piece's words, read again from the dump without its secrets, as the type of file it was first read as (`media_type`), never by its stored name. One that couldn't be searched, such as a picture, has none. `GET …/pieces/{id}/file` is for you alone, and refused (409 `text_only`) for a file with a secret in it.
- **The [self-check](stack.md#jess-doctor---security)** doesn't search `imports/` for keys: a dump may well hold some.

## Importing again

`comparing.py`: each piece beside the earlier ones of the same `source`, whatever its case, each as the last dump that held it had it.

- **Matched** by its id in its table, else by its path, else by its hash for one that moved (`moved_from`). A row with no id is matched by its hash, then by its place among what is left. A table under a new name is the one it shares the most rows with.
- **`compared`** is `same`, `changed`, `new` or `refused` (you refused it, and it is the same). What was decided is carried over until the content changes; what it became, always. An answer about an earlier dump is carried over to the later ones already read, unless they have an answer of their own, and Undo takes both back.
- **What it became** (`versions.py`): an item, by its last recorded change, or a page of the brain, by its version. `became.changed_since` says that it is another now, or is gone.
- **Your answers** are written by the command `imports.decide`, or by `decide` in the change set that makes something of a piece. That is all the command layer records of these tables, so Undo takes it back.

## Deleting it

- **When** (`deleting.py`): 30 days after the last answer, once no piece waits for one; at once with `DELETE …/{id}/dump`; at once too for one that failed; and 30 days after it was started for one never sent whole. The rows stay.
- **How:** the job `imports.delete` deletes the folder, then writes `deleted_at`. The loop queues it again until that is there.
- **In no backup** and no snapshot. After going back to a time or a restore, an import whose folder isn't there says `dump: missing` and `file_missing`, and asks for the file again: added under the same source, its pieces are told as the same. A cut upload starts again from the beginning.
- **A folder with no import,** as after going back, is deleted after 30 days.

## Tests

`tests/test_imports.py` (a cut upload, importing again, deleting, a job cut short, a missing folder), `tests/test_imports_secrets.py` (keys in no table, log or answer), `tests/test_unpacking.py` (each way an archive could get out or never end, and a process taken over), `tests/test_secrets_in_text.py`, and `tests/test_compose.py` (no other container mounts it). `tests/import_desk.py` has the desk.
