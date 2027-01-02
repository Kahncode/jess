# Notes before a meeting

What a meeting with other people is about, what is open between you, and who is there
([features §14](../spec/features/05-routines-and-daily-work.md); tech §1.3, §1.5; migration 0072;
`jess/commands/meeting_notes/`), in the API and beside the event in the [Week](web-plan.md#the-week). No card and no
notification tells of them.

## When

- **The routine** "Notes before meetings" (`calendar.notes`, `routine.py`) runs every 15 minutes, turned on once a
  calendar was read; turned off afterwards, it stays off. With no meeting that needs notes it is skipped, and no model
  is called.
- **Which meetings** (`choosing.py`): from 5:00 where you are, those of today still to come, at a time, on a calendar
  you own, that you didn't decline and Jess didn't make, with a guest who isn't you at another account. A meeting with
  nobody else has no notes and costs nothing. One on whole days has none either.
- **Made again** when its title, its description, its guests or its day change. At another hour of the same day, they
  still hold. Between such a change and the new notes, the API gives none.
- **Once:** its row is claimed by the run before it starts, up to 10 meetings a run. A failure of the meeting's own,
  such as an answer that never holds or a mailbox that can't be read, is tried three times. An outage of the model or a
  spending limit uses up none of them: they wait for the next time.
- **One meeting in two of your calendars** has notes for each.

## What

- **By code** (`gathering.py`): each guest's address, whom you know by it (a claimed address is nobody's), and your last
  contact, with its page at Google. Up to 20 guests, then how many more.
- **By one typed call** (`reading.py`, `meeting-notes.md`), of the [reader](outside-words.md), a tainted run with no
  tools and no grant, on the model for `classifier`: up to 3 lines on what it is about, and up to 8 on what is open. It
  is given the event, up to 20 open items with these people, and the latest email of up to 5 threads with them in the
  last 60 days, each cut to 4,000 characters, from the accounts whose mail is on.
- **Each line names its source** by number, and code makes the link: the event, the item, or the email's thread. An
  answer with a line from no text it was given is refused, and asked again once.
- **An email that seems to give Jess orders** is left out, with its [warning](outside-words.md). When something couldn't
  be checked, no notes are made until it can.

## Where they stay

`meeting_notes` has one row for each event of the calendars' copy, and goes with it. An email's text is kept nowhere but
in the lines it gave.

- **Only the API gives them:** `notes` of each event in `GET /api/calendar/events`. `calendar_read`, the tool of the
  agents, answers the same events without them, and no tool answers them, so a run that writes to these guests can't
  pass them on.
- **Never at Google:** nothing that writes an event reads them.
- Their text is a model's, from someone else's words: the Week shows it as text.

## Tests

`tests/test_meeting_notes.py`: from the routine to the API, when they are made again, what costs nothing, and that
neither Google nor a tool's answer ever holds them. The run's own row is in `tests/model_run_rows.py`,
[the table of runs](runs.md#the-table-of-runs).
