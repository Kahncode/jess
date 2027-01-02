# The files of a project

The files a project keeps: plans, comparisons, pictures, whatever you or Jess maintain with it
([features §15](../spec/features/05-routines-and-daily-work.md), [tech §4.9](../spec/technical/04-ai.md);
`jess/commands/project_files/`, `jess/api/project_files.py`, `jess/tools/project_files*.py`; migrations 0136 and 0140).
They stay, unlike [the files of a task](workspaces.md). No screen shows them yet. They are in Jess or in Google Drive.

## Places

A place is where the files of a project are kept. All do the same seven things (`Place` in
[places.py](../../jess/commands/project_files/places.py)): list, read, save a version, list a file's versions, bring
one back, rename and remove. [tests/test_file_places.py](../../tests/test_file_places.py) runs the same tests on every
place.

- **To add one:** write the class, with `put_back` too, which an undo calls; register it with `register_place`, which
  makes its name a choice and has that test run on it; and add its name to the `place` constraint of the two tables.
  Where they differ from the usual, also give `keeps_removed` (whether what is removed stays in its history),
  `check_leaves` (what can't be moved away) and `outside` (the file's account and its comments).
- **The choice** is a space's, or a project's own, which wins (`file_places`). Without one, it is in Jess. It says where
  new files go; those already kept stay where they are until moved. A space's goes with the space.
- **Drive is suggested** (`suggested` in the API) once an account lets Jess keep files there, until you choose.
- **Moving** (`project_files.move`) also makes the place the project's choice.
  - Every file is copied first, then the rows change in the same transaction: a failure takes the copies back and moves
    nothing.
  - What the other place can't have stays where it is, still the project's, and the answer says which and why (`stay`):
    a Google document, a file over 10 MB on its way to Drive, or one that others see there, which Jess never takes
    away from them.
  - From a folder of yours that Jess may only read, nothing moves: the answer names the permission it lacks.
  - Once that is committed, a job for each file removes it from the place it left. It leaves a file that changed there
    since.
  - From Jess, the earlier versions stay in its history (`history_in`). From Drive, whose trash is emptied, they come
    too, the oldest first. A file with one that can't be read stays in Drive as well, and the answer says so
    (`not_whole`).
  - There is no undo: move them again.

## In Jess

In `files/<project's id>/` of the [data repository](backend.md#data-repository), one commit for each change, so a
version is a commit's id (`jess/data_files.py`).

- **Text is in git, the rest in git LFS**, by the file's extension (`TEXT_SUFFIXES` in `jess/data_lfs.py`): Markdown,
  CSV, code and the like are stored as they are, and a picture or an office file as a pointer, with its content in
  `.git/lfs/objects/`. There is no LFS server, and no limit of size but the disk's.
- **A pointer is never given for a file.** When its content is missing, reading it answers `503`
  `files_unavailable`. A file that is itself a pointer is refused.
- **Never all in memory:** what you send is written to the disk as it comes, and read back in pieces.
- **A save leaves the last version whole until the new one is committed.** The new file is written in
  `.git/jess.files/`, on the same disk, the old one is set aside by a rename, and put back if anything fails. A full
  disk answers `507` `disk_full`; a change whose transaction fails afterwards is taken back. What a process cut short
  left there is deleted by the nightly backup, once it is two days old.
- **Who made a version** is its commit's author, and its address says whether someone else's words may be in it. An undo
  keeps both from the version it restores. A commit of the repository's own, such as going back to a time, counts as
  yours, with someone else's words.
- **A file's history** is that of its path, and of the one it had before a commit that only renamed it, always in the
  same project. Git's `--follow` isn't used: it takes a similar file, even another project's, for an earlier version.
- **Reading gives the version Jess recorded**, from git, never the file in the folder: what was just changed there by
  hand is read once it is recorded. A version that isn't in the repository, such as one newer than the backup it was
  restored from, answers `404` until then.
- **A path stays in its project's folder** (`checked_path`): no `..`, absolute path or link out of it, nor a name
  starting with `.git`, which answers `422` `bad_path`.
- **Files changed by hand** in that folder are recorded as yours before the next change to the project's files, and each
  night.

They are in [the backups](backups.md#local-backups), LFS objects included, and
[go back to a time](backups.md#going-back-to-a-time) with the rest.

## In Drive

In a folder named "Jess" with one for each project, made with the first file, or in a folder of yours
(`in_drive.py`, `drive_account.py`). What is asked of Google, and what the vault refuses, is in
[Drive](drive.md#a-projects-files).

- **The account** is that of the project's space, or the only one that allows Drive. With several and none for the
  space, it asks you to choose.
- **A folder of yours** (`PUT /api/project-files/folder`, `pointing.py`) has to be among those you let Jess see. A
  project with files in another folder of Drive is refused (`move_first`), as is a folder another project has.
- **A version is a revision of Google's**, named `<file>:<revision>`. Each one Jess saves, and the one before it, is
  kept for good (`keepRevisionForever`): Google drops others after 30 days, or 100 revisions. It keeps 200 at most for a
  file, after which a save is refused.
- **Who made each** is in `drive_versions`, also of what an effect wrote once you said yes. One that isn't there is
  yours, with someone else's words.
- **Files stay what they are:** a Word document isn't turned into a Google one. A Google document in the folder is read
  as text, has no version to come back to, and is changed only by an effect. A file is 10 MB at most.
- **The folder is listed again for each command and each read,** so what you changed there is known first. Two files of
  one name get two paths, a name that no path may have gets another, and nothing is renamed in Drive. A folder that is
  gone is an error: its files are never taken for removed. Only one Jess made, with no file known in it, is made again.
- **Never saved over:** the version is compared by Jess, then by `secrets` just before it writes. Google can't compare
  it itself, so an edit in the instant between isn't seen; it stays in the file's history.
- **Removed is in the trash**, for 30 days, from where an undo brings it back.
- **A missing permission** answers `503` `drive_not_allowed`, with the permission and the account. When a run needs it,
  one card says which it is, with a link to where to choose it (`jess/commands/connections/drive_card.py`). It closes
  once you sign in with it.

## Comments and shared files

In `jess/tools/project_files_shared.py`, for a file in Drive.

- **Reading or taking a file** also gives its open comments with their answers, 30 threads at most, and what you changed
  since Jess's last version, as a diff (`at_work.py`). They are someone else's words.
- **`project_files_answer`** answers in the comment's own thread. It is an [effect](drive.md#changing-files): it asks
  when others see the file, and its card shows the comment. A thread with a newer answer isn't answered.
- **What others see isn't saved by itself.** `project_files_save` refuses it (`asks_first`), and
  `project_files_save_asking` makes it an effect, for text alone. An edit made while the card waits ends it: your yes
  never saves over it.

## Saving

Each save, rename, removal and bringing back names the version it started from. If the file has changed since, it
answers `409` `old_version` and changes nothing. The API gives the file's `current` version with it, and a tool doesn't:
Jess has to read the file to have it. A new file at a path in use answers `409` `path_taken`. Bringing back
an old version makes a new one with its content. Each change is a change set, and undoing it is a new version too.

## Whose words they are

A file counts as the words of whoever wrote it (D193).

- What you add may be someone else's, so it taints a run that reads it, unless it was sent as typed by you
  (`typed=true`). What you type over a file that holds someone else's words still counts as holding them.
- What Jess saves does if its run was tainted, or if the task's file it saved was.
- A run that reads any file in Drive is tainted, as with [all that is read there](drive.md#finding-and-reading).

## What a run reaches

`project_files_list`, `project_files_read`, `project_files_take` (among the task's files, for code to work on) and
`project_files_save`, with [two more](#comments-and-shared-files) for what others see. A sub-run can't save, a script
can only list and read, and so can a try of a routine's part. A [chat of another agent](agent-keys.md#talking-to-jess)
has none of them.

- A run about a project, or anything under it, reaches that project's files. In a chat, those of each thing it is about.
- About something in a space but in no project, it reaches those of that space's projects. About nothing, none.
- The tool checks it in the database at each call, and answers the same for a project that isn't the run's as for one
  that doesn't exist.
- When Drive can't be looked at, the list gives the files as last seen, and says why (`unread`).
- What is read is recorded in `run_sources` as the project's, and as a file in Drive when it is there.
- Only text is read, 20,000 characters at a time. A file over twice `workspaces.max_mb` can't be taken (`too_large`), as
  a run holds the task's files in memory.

## The API

| Route | What it does |
| --- | --- |
| `GET /api/project-files?project_id=…` | the files, and the project's place |
| `POST /api/project-files` | adds a file: its content is the body |
| `GET /api/project-files/place?space_id=…` | a space's choice |
| `PUT /api/project-files/place` | changes a space's or a project's |
| `PUT /api/project-files/folder` | points a project to a folder in Drive, or to one Jess makes |
| `POST /api/project-files/move` | moves a project's files, and says which stay |
| `GET /api/project-files/{id}/content` | the file, or its `version` |
| `PUT /api/project-files/{id}/content` | saves a version: its content is the body |
| `GET /api/project-files/{id}/versions` | its versions, the newest first |
| `POST /api/project-files/{id}/bring-back` | brings one back |
| `PATCH /api/project-files/{id}` | renames it |
| `DELETE /api/project-files/{id}` | removes it |

Names, paths and contents are never in the log. The two that take a file are declared `@takes_file`
([the API guide](../guides/api.md#the-apis-guard)).

## Tests

- `tests/test_file_places.py`: every place, a full disk, and paths that leave the folder (security).
- `tests/test_project_files.py`: the API, 200 MB with the API's memory limited, undo, going back and moving.
- `tests/test_project_file_tools.py`: what a run reaches (security), and whose words a file is.
- `tests/test_files_in_drive.py`: moving to Drive and back, a folder of yours, and edits there meanwhile.
- `tests/test_project_files_shared.py`: comments, their answers, and the permission's card.
- `tests/test_google_drive_projects.py`: what the vault lets through (security).
