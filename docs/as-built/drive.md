# Drive

What Jess sees in an account's Drive, as you choose it, and what it does there
([features §18b](../spec/features/07-security-and-connectors.md), [tech §5.1](../spec/technical/05-connectors.md), D184,
D192, D193; migration 0107). Files are found, read and changed where they are, and never copied. `jess/commands/drive/`,
`jess/providers/files.py`, `jess_secrets/google/drive*.py`. Part of the [backend](backend.md).

## What you allow

- **Per account:** `connections.drive_sees`, `drive_write` and `drive_folders`, changed by
  `PUT /api/connections/{id}/drive` (the command `connections.choose_drive`). Each choice has the one before in it. The
  files Jess makes are always seen, and it may always change those.

  | You choose | Google is asked for |
  | --- | --- |
  | only files Jess makes (default) | `drive.file` |
  | also notes from Google Meet | and `drive.meet.readonly` |
  | also folders you pick, or all of it | and `drive.readonly`, or `drive` to file things there too |

- **Folders** are kept by Google's ids, at most 50, given by their links: a list of all your folders is what the vault
  keeps from Jess (D192). Their names are read at Google each time, by `GET /api/connections/{id}/drive`, with how many
  files are in each, and stored nowhere.
- **More** works once you signed in for it: what isn't allowed yet is in the connection's `missing`. A wider permission
  stands for those within it (`lacking` in [`shared/sign_in_contract.py`](../../shared/sign_in_contract.py)).
- **Less** is so at once, whatever Google still allows: `secrets` is told before the choice is committed, and when it
  doesn't answer, nothing changes. It is told again each time a Drive is opened
  (`jess/commands/connections/drive_limit.py`), with the account's row locked, so an undo or going back to a time
  reaches it too. That transaction ends before Google is asked for the folders' names and counts, so a choice never
  waits for them.
- **The setup's test** (`GET /api/connections/{id}/drive`, after the account's own test) checks each permission of the
  choice, asks Drive once, and looks for each folder. What it finds never breaks the connection. The Google guide has
  you turn on the Drive API for every account, as the files Jess makes are always asked for; one switched off is said,
  with its link.

## What the vault lets through

`secrets` keeps your choice in the vault's file (`drive_choices`), and the folders of yours that projects keep their
files in (`drive_projects`). Both go with the account when you remove it. With no choice,
only the files Jess makes are seen. [`drive.py`](../../jess_secrets/google/drive.py) writes every request to
Google itself: of what `jess` asks, it takes only the file, the words and the event.

- **Where a file is,** [`drive_limits.py`](../../jess_secrets/google/drive_limits.py) reads at Google for each request.
  A file passes when it is:
  - in a folder you picked, however deep. A moved file counts where it is now. One request looks up 200 files and
    folders at most: past that, what isn't known to be inside counts as outside;
  - attached to an event of a calendar you own that isn't cancelled. `jess` names the event, and `secrets` reads it;
  - made by Jess: `secrets` puts a mark on it (`appProperties`, private to your Google app), and refuses to let `jess`
    write one;
  - in a folder Jess made, however deep, whoever put it there. By default, when you let Jess see only the
    files it makes, this doesn't apply.
- **A shortcut** passes only when its file does, as its name is its file's.
- **Outside, a file is answered as one that doesn't exist.** A search gives the files that pass, reads Google's pages
  itself (6 of 50 at most), and says neither how many it left out nor that it did. Where a file is, is never in an
  answer.
- **When Google doesn't say where a file is** (too many requests, a failure), the whole request ends with Google's
  answer: the file isn't called missing, a search doesn't give a part, and nothing is changed. Only a 404 means that a
  folder or an event isn't there.
- **How many files are in a folder,** [`drive_counts.py`](../../jess_secrets/google/drive_counts.py) counts at Google,
  with those in the folders below: a number alone, and only for a folder Jess may read. Shortcuts aren't counted. It
  takes 5 requests at most: past that, the answer says that there are more. When Google doesn't give the number, the
  screen shows the folder's name without it.
- **A file in the trash** isn't seen.
- **Changes** ([`drive_writes.py`](../../jess_secrets/google/drive_writes.py)): one file at a time, never a folder, only
  as the very [effect](effects.md) allowed, at the version it was allowed for. Google has no such check, so an edit in
  the moment between is not seen. No request deletes for good.
- **For a project's files,** [the calls below](#a-projects-files) and no other.
- **The self-check** (`python -m jess secrets drive-rules`, which `jess doctor --security` runs) tries these rules on
  invented answers.

### A project's files

[`drive_projects.py`](../../jess_secrets/google/drive_projects.py) writes,
[`drive_inside.py`](../../jess_secrets/google/drive_inside.py) reads. Where the files are is in [the files of a
project](project-files.md#in-drive).

- **Read:** what is in a folder and below it, a file's revisions and what one held, and a file's comments. Only of files
  that pass the rules above.
- **Written:** a folder, a new file, a new version, a name or a place, the trash and out of it. Only in the folders Jess
  made, or a folder of yours that a project points to (`projects` in what `secrets` is told), if you let Jess write
  there.
- **Each change to a file names the revision it is of,** and is refused (412) when the file has another. Only bringing
  one back from the trash names none.
- **What others see is refused** (423): it takes an effect, with your yes. So no grant is needed for the rest.
- **A run never puts a file you made in the trash.**

## Finding and reading

- **`drive_find`** asks each Drive's own search, or gives the files attached to an event of your calendars. It counts
  the Drives that didn't answer. With only Meet's notes chosen, a search finds none of them: they are found by their
  event.
- **`drive_read`** gives ten passages from a position, with the file's link. Google's documents and slides are exported
  as text, a spreadsheet's first sheet as CSV. All of it goes through
  [the process that reads documents](sources.md#the-process-that-reads-a-document).
- **Not read:** pictures, scans, recordings, kinds that need [a reader of their own](sources.md#any-other-kind), and
  files over 10 MB. The answer says so.
- **All of it is [someone else's words](outside-words.md),** also in files you own (D193): it taints the run. Each file
  is in `run_sources` (kind `file`), and a text for someone else says on its card that a file of your Drive was used
  (`sharing.py`).
- **Kept:** nothing but excerpts. A file's text goes to no table and no log; a passage that seems to give Jess orders is
  quoted on its [warning card](outside-words.md), and what Jess writes from a file is kept where it writes it.

## Changing files

Effects of `filing.py`, by the tools `drive_create`, `drive_change`, `drive_move`, `drive_share` and `drive_delete`.
None is given to a sub-run. Those on [a project's files](project-files.md#comments-and-shared-files) make two more:
changing one, and answering a comment (`answering.py`).

- **Creating, changing and moving** a file only you see happens at once when you ask in a chat, or by your rule;
  otherwise it asks. A new file is a Google document made from Markdown, or plain text. An existing one can be changed
  when it is a Google document or a text.
- **What others see always asks:** a shared file, or a place in a shared folder. `secrets` reads whether it is shared,
  and refuses it without your yes.
- **An answer to a comment** is in its thread, where whoever sees the file reads it, so it asks when the file is
  shared. It is refused once the thread has a newer answer.
- **Sharing and deleting ask each time** (`Limit.EACH_TIME`): no rule can allow them, and the card has no "Don't ask
  again". A file is shared with one person by address, never by a public link. A deleted one goes to the trash for 30
  days.
- **No Undo in Jess:** Drive keeps the versions before, and what is in the trash.
- **Without an answer** from Google, the effect is `uncertain`.

## The screen

"What I see in Drive", from Change on the account ([front end](web-connections.md#connections)):
`web/src/routes/settings/drive-page.tsx`. It says that Google allows more than Jess uses, also when an earlier sign-in
still does. Back from Google, it shows what each permission's test found.

## Tests

`tests/test_google_drive_broker.py` and `tests/test_google_drive_changes.py` (the limit and the changes, on the broker
itself), `tests/test_drive_choice.py` (the choice and the test), `tests/test_drive_tools.py` and
`tests/test_drive_changes.py` (the tools, no text kept, what asks). Those of a project's files are
[with them](project-files.md#tests). The fake Google has a Drive (`tests/fake_google/drive_api.py`), with revisions and
comments (`drive_history.py`).

Whether `drive.meet.readonly` covers the notes attached to an event was not tried on a real account (tech §5.1).
