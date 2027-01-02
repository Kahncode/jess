# Captures

What you add, kept until it is sorted ([features §5](../spec/features/02-onboarding-and-capture.md),
[tech §1.16](../spec/technical/08-interface-and-checks.md), [§6.3](../spec/technical/06-providers.md); D105, D108 to
D111, D114, D115; migrations 0045, 0047 and 0052). `jess/commands/captures/`, `/api/captures`, table `captures`. Part of
the [backend](backend.md). `tests/test_captures.py`, `tests/test_transcribing.py`, `tests/test_sorting.py`,
`tests/test_sorting_answers.py`, `tests/test_sorting_outside.py`, `tests/test_learning.py`.

- **Once:** the device gives the id, which is also its idempotency key. The same id again answers what is there,
  whatever its key, and two at once take turns.
- **A typed line** (`POST /api/captures`) makes a candidate item in the same command (`captures.add_line`), with its
  project, labels and priority. The capture keeps them too, as said by you. Undoing it removes both. A text of several
  lines or over 500 characters, and any text pasted or shared, waits as one capture, with no item.
- **What no longer exists** of what was said beside it, such as a project removed since, is left out. Without a space,
  it goes in your first one. While you have no space at all, as when the setup was skipped, a typed line waits as a
  capture with no item.
- **Outside material:** all but `typed` and `voice`. The code decides, not the device, and a constraint holds it.
- **A file** (`POST /api/captures/{id}/file`) is the body itself. Its first bytes must agree with its type (`files.py`):
  webm, ogg, mp4, wav, flac, mp3 or aac up to 64 MB, or jpeg, png, webp, gif or heic up to 20 MB. It is in the folder
  `captures.root` names (`/srv/jess/captures`), under the capture's id.
- **States:** `waiting` for its text, `failed` with a code, a reason and the next try, `to_read` by you (read first),
  `to_sort`, with a failure's reason when it couldn't be, `sorted`, and `undone` after Undo all. `PUT …/text` sends the
  text you read, `POST …/try` tries now, or sorts again what was undone, `DELETE` removes it and its file for good, but
  is refused (409 `became_item`) once it is an item or sorted. `GET /api/captures` lists those not sorted, or undone,
  the newest first.
- **Live:** the table isn't recorded by the command layer, as undoing a transcription couldn't bring the recording back.
  A trigger of its own writes the event `captures` when one is added, removed or changes state.
- **A file of any kind** (`source=file`) becomes a [source](sources.md) instead: the capture is `sorted` at once with
  its `source_id`, and keeps no file of its own.

## From recording to text

The job `captures.transcribe` (`transcribing.py`):

- **Pieces** (`sound.py`): decoded with PyAV as the kind of file it is and no other, then cut every two minutes at most,
  in the middle of the quietest 300 ms of the last 30 seconds. They follow each other with nothing left out or twice.
  The text of each is stored as it comes, so the next try starts after it.
- **The call** (`jess/ai/speech.py`): through `secrets`, to `POST /audio/transcriptions` with zero data retention asked
  for, reserved in the ledger by the length of the sound and settled at OpenRouter's figure. A recording you made counts
  as typed, so no limit stops it (D99); a shared one is refused at a limit.
- **Failure:** the file stays, and it goes again after 30 s, 1, 5, 15 and 60 minutes, then every hour.
  `unreadable_recording`, `nothing_heard` and `recording_lost` wait for you.
- **One job at a time:** a job holds a capture for five minutes, renewed at each piece. One cut short is taken over
  after that.
- **Success:** the job `captures.tidy`, queued with the text, deletes the file. It also sweeps what a failed upload left
  over an hour ago.

## Sorting

Once a capture has its text, or is a picture, the job `captures.sort` (`queueing.py`) starts a [run](runs.md) of the
kind `model`, `captures.sort_run` (`sorting_run.py`): one typed answer of a model, with no tools, that code carries out.

- **What the model is told** (`knowing.py`, `interpreting.py`): the day it was said where you are, your language, and
  your projects, labels, windows and the open tasks closest to its words, each under a short name such as `P1`. It names
  no id, and one it wasn't given is an answer that doesn't hold.
- **What it answers:** for each thing, what it is, its title, owner, project, labels, due day, length, place and
  windows, [the people named](people.md#names-said-in-words) and whether it needs to reach them, whether it is one
  already there, and how sure it is of each. Unsure of what it is, its project, day, length or match, it must ask, with
  full answers to choose from. An unclear label, place or window is left out. A place it names is one you already use
  when code finds it by its contact's name, or by the words you found it with on Google Maps
  ([places](calendars.md#places)).
- **What code does** (`placing.py`, `sorting.py`): the command `captures.sort` writes everything in one change set, its
  cards included. Clear things are added; a project only when it was clearly named; Jess's own or shared work only when
  you said so. What you typed as `#`, `@` or `p1` always wins, on a task already there too: a project moves it, but for
  what a [source](sources.md#going-through-it) says of it. The first thing of a typed line becomes the item it already
  had.
- **The same thing** is found by the model among those shown, and by code when the titles are the same in one project.
  It fills in what the task lacks and overwrites what is there only with a due day said anew, what you typed as a
  shortcut, or what you answered. Titles that came from outside are never shown to the model that reads your own words:
  code alone compares them. Labels a tainted run named are left out too. Something close added while the model read
  makes it read again, shown all that comes close, and one capture is sorted at a time.
- **Where each ends:** planned or ready for the next replan, set aside (someday, and notes about nothing there is),
  waiting, or a candidate with its card in the Inbox. A note about a task or a project goes into its notes, its title
  first.
- **This week:** something said to be for it becomes an [objective](weekly-objectives.md) of the week, which is what
  lets it be [placed before the next replan](replanning.md#between-replans).
- **Failure:** an answer that doesn't hold twice, or that finds nothing in your own words, keeps them whole as a
  candidate, with a card (`unsorted`); a text from outside is then proposed whole.
  - Any other failure, a picture's answer that doesn't hold included, leaves the capture `to_sort` with its reason,
    tried again after 30 s, 1, 5, 15 and 60 minutes, then every hour.
  - `picture_lost` and `stopped` wait for you, and `held_back` for your answer to [its card](outside-words.md).
  - `no_vision` asks you to pick another model for pictures, which the next try uses. It is background work, so a limit
    can hold it.

### Questions

One card for each question, of the kind `captures.question`, all raised together (`asking.py`), to answer within two
days, or sooner when it is due sooner. Its thing stays a candidate, which no plan takes, also after that time. Later
leaves the card under No rush. The answer, or your own change of the thing, adds it, and what it gives replaces what was
read; what it doesn't give stays. Answering that it is another one than the task there adds it, whatever its title.
Making it `waiting` needs who and what (409 `wait_needed`).

Finishing or dropping its item closes the cards; opening or bringing it back raises the unanswered ones again. A
candidate that its capture was sorted without, as a line you dropped before, is a plain task once it is brought back.

### From outside

A picture, and anything shared or pasted, is read by a tainted run that may use the command `captures.propose` alone: it
writes no item, whatever the material says, but for the kinds you allowed yourself.

- A text is first [checked for orders to Jess](outside-words.md): one that seems to give some is held back with a card,
  and one that can't be checked waits.
- A picture goes to the model for `vision`.
- A new thing of a kind you allowed is added at once ([below](#adding-without-asking)).
- The others wait in `capture_things`, with one card for them all (`captures.proposals`).
- Your yes adds them, together or one by one, as items marked as from outside. Its words never go into an item of yours,
  whose mark can't change: the details of a match, or a note about something of yours, become a note of their own beside
  it, set aside and marked.

A thread of emails is a capture too, of the source `mail`, which no device can add:
[the sorting of new mail](mail-sorting.md#tasks-found) proposes what it finds there on the thread's one card, and so
does [going through it](sources.md#going-through-it). A file gone through has one too, and so have
[the notes of a meeting](after-meetings.md), of the source `meeting`, which no device can add either. That card is
raised again when what is proposed is no longer the same things, not only when their number changes.

### Reviewing one

`GET /api/captures/{id}/review` gives each thing in the order it was said, with its outcome (`added`, `matched`,
`asked`, `proposed`, `skipped`, `unsorted`, `remembered` for a fact, `offered` for [work Jess could do](work-offers.md),
`nothing`), its reading, its item, its project and its questions, and for what a [source](sources.md#going-through-it)
said, the excerpt with the link to its passage.

- `POST …/accept` and `…/skip` take some of what is proposed, or all; `accept` with `skipped_ids` also leaves those out,
  in the same change set.
- `PATCH …/things/{thing_id}` changes how one was read; `same_as: null` adds it as another. Once it has an item that is
  settled, the change is made to the item, and what only the item's page can do is refused (409 `cant_become`).
- `POST …/undo` is Undo all: only what the sorting changed, with the times Jess gave the new tasks by itself and the
  questions you left for later, and 409 `changed_since` when you changed one of them after.

### Usual lengths

`jess/commands/learning/lengths.py`: the median length of the last 20 tasks done of one mode in one project (the nearest
above, or none), once there are three. The model is told them, and code uses them wherever you didn't say the length, in
a capture, in a chat and for the steps of a split. With fewer, or in a project that is new or still unclear, the model's
own estimate stays. A task already there keeps its length. These are lengths as said: a plan corrects them by
[what is learned](scheduling.md#what-is-learned).

### Adding without asking

`answers.py`, `trusting.py` and `captures/outside.py`, table `proposal_answers`, migration 0052 (D134):

- **The count:** each thing proposed is `accepted`, `changed` or `refused`, by space, source (`pasted`, `picture`,
  `shared`, `mail`, `file`, `meeting`) and kind (`task`, `project`, `waiting`, `someday`, `note`, `fact`, `update`), in
  the change set of your answer, so undoing it takes it off. A change or a no starts the row again, and a capture counts
  once however many things it holds.
- **The offer:** after five yeses in a row, the job `trust.offer` raises one card. Your yes writes a
  [trust rule](effects.md) `tell` of the connection `jess`, such as `add.shared.task`. It is raised once for a kind,
  source and space, whatever the answer: taken back in Settings, it is allowed again only there. No run can answer a
  card or write a rule.
- **What it allows:** only what is new, clear and in no new project. What matches something there, or has a question, is
  still proposed. It stays marked as from outside.

### Splitting a big task

`splitting.py` and `split_run.py`: the command `items.split` adds up to 20 steps under a task or project in one change
set, so one Undo removes them all.

- They take its owner, due day, priority and mark as from outside; a step that comes after another is blocked by it.
- From the item's More menu (`POST /api/items/{id}/split`, then `GET …/split/{run_id}` until `done`), a run of the model
  for planning writes them; in a chat, the model writes them itself, for the tool `items_split`.
- The words of an item from outside are [checked and marked](outside-words.md) first; when they are held back or can't
  be checked, the run fails and says so, and nothing is split.
- Unasked, a capture is split only for something in your own words that the sorting read as needing several sessions and
  that has no steps yet; Undo all of the capture takes them back too.

### Suggesting a label

`areas.py`, table `item_areas`: when none of your labels fits something in your own words, the model names its area of
life, in a chat too (`area` of `items_create`). Once three open items without a label share one, the job
`labels.suggest` keeps the label as `suggested` and raises a card with those items. Your yes puts it on them; your no
keeps it as `declined`, and neither is suggested again. Making or renaming a label to that name yourself still works,
and closes the card.

### In a chat

The tool `items_create` follows the same rules: it adds nothing when something close is there, and answers with what may
be the same. The model then uses that one, or creates it with `not_same_as`. `for_this_week` makes it an objective.
Compaction leaves out a task whose title is open already.
