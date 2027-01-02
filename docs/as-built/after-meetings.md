# After a meeting

The notes of a meeting that ended, gone through once they are there, whichever app took them
([features §5b](../spec/features/02-onboarding-and-capture.md), [tech §2.9](../spec/technical/02-data.md)).
`jess/commands/after_meetings/`, with its tables in `jess/db/notes_search_models.py` (migration 0121). Recording a
meeting isn't Jess's; the notes made before one are [another page](meeting-notes.md).

## Asking for it

A [routine](routines.md) with the built-in part `meetings.go_through` (`in_routines.py`), which starts on the meetings
that end: all of them, or only those in one of your calendars (`calendar_id`), with someone (`who`) or in a project. A
chat makes it.

- **Its setting** `services` names the connections that may have the notes, as you call them. A file attached to the
  event needs none: it is looked for wherever you let Jess see such files.
- **The part fails and says so** when there is no connection of that name, or nothing could give notes at all.
- It shows nothing by itself, so a meeting that ends notifies nobody. Run by hand, it is for the meetings that ended
  since the routine last ran, a day at most.

## Looking for them

Each meeting has one row in `notes_searches`, by a key that is the same in all your calendars, however many routines ask
for it.

- **When** (`searching.py`): 5, 15 and 30 minutes after the end, then 1, 2, 4, 8, 16 and 24 hours. The job
  `meetings.look` starts each look, a run `meetings.look_run`: a reader, tainted, with no tools.
- **A file of the event** (`attached.py`): the files attached to it, in the Drive of each account whose calendar has it.
  One is notes when it changed since the meeting began and a model, given how it begins, says so.
- **A connected service** (`in_service.py`): a sub-run that has the tools of that service that read, and no others,
  makes eight requests of its model at most. It answers with the call whose answer holds the notes, and with the title,
  the time and the people as the service wrote them.
- **Code decides** (`matching.py`): each of these must be in what the service answered, word for word. The start must be
  between half an hour before the meeting and half an hour after it. The title must be like the meeting's, or someone in
  it must be a guest. Notes that name addresses, none of them a guest's, are another meeting's, and so are those whose
  title is closer to that of something else you have then. When it is as close to both, only the people count.
- **Its limits:** a service that says to wait is asked again after that long, and no look asks it sooner
  (`notes_waits`). A refusal, an error or empty notes are no notes for now, never a failed run.

## Going through them

- **Once each:** a place that gave notes isn't asked again. When another place has none yet, Jess waits for it for half
  an hour, then takes the fullest. The same notes for another meeting are the source already there.
- **Copied or linked** (`keeping.py`): those of a service are copied, a source of kind `meeting` whose text is kept,
  unless the service is set to `links_only` (`PATCH /api/mcp/servers/{id}`). Those in Drive are only linked: their text
  is read again where it is each time, and only the excerpts are kept.
- From there they are [gone through as any source](sources.md#going-through-it), on one card. Their proposals have a
  line of their own in the [trust rules](captures.md).
- **Kept meanwhile:** the copy a service gave while another is waited for, in `found_notes`, as some services let notes
  expire. It is deleted when the search ends, however it ends.

## When they don't come

A day after the meeting the search ends, with no alert and no card. The next evening wrap says so once, with
`wrap.no_notes` (`in_the_wrap.py`), for a meeting of the last seven days. A meeting that left your calendars, or that
ended over a day before it was asked for, isn't told of.

## Tests

`tests/test_after_meetings.py` (notes that come late in Drive and in an invented service, those that never come, a
service asked too often, empty notes, a meeting that leaves the calendar, another meeting's, two places, linked ones,
two routines, one calendar), `tests/test_after_meetings_matching.py` (which notes are a meeting's),
`tests/test_after_meetings_security.py` (orders in them, and notes the service never gave).
