# How you write

The page that says how to write in your name, the interview that fills it, and what a draft is given
([features §14](../spec/features/05-routines-and-daily-work.md), [tech §5.1](../spec/technical/05-connectors.md); D145;
migration 0069). Part of the [backend](backend.md), in the API and on [its screens](web-settings.md#how-you-write).
[Emails](mail-replies.md) are written with it. `jess/commands/writing/`, `jess/tools/writing.py`,
`jess/chat/interview.py`, `jess/db/writing_models.py`, `jess/api/writing.py`.

## The page

One file, `writing/How you write.md` of the [data repository](backend.md#data-repository): the part for everywhere,
always there, then a part for each place and audience. A part has a name, its text, and where it holds: a channel, a
connected account, an audience in your words ("clients"), and people and companies you name. Each may be left out.

- **The API:** `GET /api/writing`, `PUT /api/writing/everywhere`, `POST /api/writing/parts`, `PUT` and
  `DELETE /api/writing/parts/{id}`, and `GET /api/writing/history`, its commits.
- **Limits** (`page.py`): 2,000 characters a part (`422 too_long`, with its `length` and the `cap`), and 30 parts beside
  the one for everywhere (`409 too_many`). Two parts can't share a name (`409 name_taken`).
- **Two saves at once:** each part has a version of its own, and a save from an older one is refused with both
  (`409 part_changed`). Saves of two parts don't get in each other's way.
- **The file and its row** (`kept.py`, table `writing_pages`) change together, as the
  [brain's pages](brain.md#files-commits-and-undo-together) do: one commit (`writing:`) a change, undone by Undo. What
  you change in the file by hand is committed and recorded as yours before the next change, and before the
  [nightly backup](backups.md#local-backups), which holds the page. A file edited into something that isn't the page is
  refused (`503 writing_unreadable`), never guessed at.
- **No run writes it:** `write_page` refuses any run, whatever command it found (`tests/test_run_grants.py`).

## What a draft is given

`how_to_write` (`drafting.py`) is the one function a draft in your name goes through. It takes the run, whom the text is
for and whether it answers them, and gives the instructions, your last emails to them, and the part used.

- **The parts** (`picking.py`): the one for everywhere, then the closest of those that hold there. A part that names the
  person comes before one that names their company, then one for the account, then one for the channel. A part for
  another channel, account or person never counts.
- **When only an audience tells** (`choosing.py`), a model answers which of those parts it is, or none, from your last
  emails to them. It can answer nothing else.
- **Your last emails to them** (`recipient.py`): up to 5, from the account the text leaves from, without what they
  quote. An email with anyone else in To or Cc is left out. Every address known to be theirs counts, never one that is
  [only claimed](people.md) or that several people share. When the mailbox can't be read, the draft goes on without
  them.
- **The language** is that of what they wrote, else of your last email to them, else yours.
- **Without a page,** a plain style.

## The interview

`POST /api/writing/interview` begins it or takes it up again; `GET` says where it is: `reading`, `ready`, `open` or
`done`. Once done, `POST` begins another.

1. **Reading** (`reading_run.py`, job `writing.read_sent`): about 30 emails you sent, spread over accounts, languages
   and people (`sampling.py`), without what they quote, read by a run with no tools. It answers what it saw for each
   part. No email is kept or given to the interview.
2. **The chat:** once `ready`, `POST` again opens it. It has its own prompt and two tools, `writing_ask` and
   `writing_propose`, and no other. It says what it saw, asks what emails can't tell one question at a time, and shows
   two versions of a message to choose from.
3. **The end:** one card (`writing.change`) with each part that changes. Your yes saves them; a part you changed
   meanwhile refuses it (`changed_since_asked`).

- **What it gathered so far** (`so_far.py`, `GET /api/writing/interview/so-far`): how many questions there were and, for
  each part of the page and each it found, what your emails showed and what you answered. Shown beside its chat; nothing
  of it is saved before your yes.
- **Nothing is asked twice** (`interviews.py`, table `writing_questions`): each topic once for each part. The chat is
  told what was asked and answered, and code refuses it a second time (`already_asked`), also when you come back another
  day.
- **Never what your emails say** (`facts.py`): addresses, links, amounts, dates, long numbers, the names of those you
  wrote to, words that look like names (also inside another, as in "Marta's"), and six words in a row that only one
  email has. The reading is asked again once, then each line that still has one is left out. A proposal with a known
  person's name, an address, an amount or a date is refused (`422 holds_facts`). A name code can't tell from a word is
  left to the prompt and to you, who read the card. What you write on the page yourself isn't checked.

## From your corrections

`learn_from_edit` (`corrections.py`) takes a draft as Jess wrote it and as you left it. A model says what changed in how
it is written, and which of the changes noted before it is the same as. Once a change is in 3 drafts, one card
(`writing.line`) offers its line for the part the draft used. Your yes adds it. A no is final, also in other words: the
model is given every line offered before, however old, with its number, beside the 50 newest that never were. The same
draft counts once, and a line with a name or an amount is never noted.

## Tests

`tests/test_writing_page.py` (the file, limits, edits by hand, backup and restore), `tests/test_writing_drafts.py`
(parts by channel, account and person; no email to anyone else), `tests/test_writing_interview.py` (what never reaches
the page, nothing asked twice, your tap), `tests/test_writing_corrections.py` (the third draft, a no),
`tests/test_run_grants.py` and `tests/test_run_table.py`, on `tests/writing_desk.py`.
