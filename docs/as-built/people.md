# People and companies

Who is around you, when you last spoke, where and when they can be reached
([features §16c](../spec/features/06-brain-and-skills.md), tech §1.5, §2.2, §3.6; D139, D140, D146; migrations 0062,
0067 and 0093). Part of the [backend](backend.md), in the API. [On screen](web-brain.md#a-persons-page): a person's one
page, in the Brain, or their name with the same parts while they have none (hours, last contact, keep in touch and
addresses), who a task is with, and how far back to look.
The rest has no screen yet. `jess/commands/people/`, `jess/db/people_models.py`, `jess/db/contact_models.py`,
`jess/api/people.py`.

## One for each page

`people` and `organisations` have one row for each [brain](brain.md) page of that kind, tied to the page's own row. The
page's name is their name, and once there is one, it is the only way to rename or delete them, so the two can't part. A
[run](brain.md#in-runs) may make a page, so one that read someone else's words may have given the name: it is then
[marked](outside-words.md) in what tools answer.

- **A person's page comes with the first thing to say** (`persons.py`): until then they are a name, addresses and a
  history, and `people.add`, `people.rename` and `people.delete` act on them alone (409 `has_page` afterwards).
  - `people.start_page` makes the page of one person, in a folder of its own when another page has the name.
  - A page made by name, by you, by hand or for a fact, becomes that of the only person so named who has none.
  - When several people have the name, `brain.create_page` and `brain_remember` refuse (409 `several_people`) with their
    ids; a fact kept before a chat is shortened is then left out.
  - A company always has a page.
- **From either side:** the brain's commands write the row with the page, in the same change set, and the API of people
  runs those commands. A page made, renamed or deleted by hand is followed when the
  [outside edits](brain.md#files-commits-and-undo-together) are recorded.
- **Renaming keeps everything:** tasks, hours, addresses and company are tied to the row, which stays. Their page's
  frontmatter holds the row's id (`jess_id`, `identity.py`), so a file renamed by hand is still theirs, even with
  nothing written in it. Jess writes it when the page is made, or found made by hand; a copy of a page gets its own, and
  a save can't change it. Without an id, a file that is gone and a new one are the same page when their text is the
  same, or at least half of their words, and no other file could be it.
- **Deleting** a person's page deletes their addresses, their hours and who items are with; a company's leaves its
  people with no company. Undo brings it all back.
- **The same name** is allowed, in two folders: they are two people, told apart by their id everywhere.

A page from before migration 0062 gets its row when it next changes, by a command or by hand.

## Those you wrote to

Everyone you wrote to is added, from the headers of what you sent: no model is called, and the text is never asked for
(`from_mail.py`).

- **How far back** is chosen for each account with mail on, `PUT /api/connections/{id}/people`: `none`, `three_months`,
  `year` or `everything` (`connections.people_back`). Until you choose, mail adds nobody. From then on,
  [new mail](mail.md#reading) adds who you write to, whatever you chose. Choosing further goes on from where it was;
  choosing less takes nobody away. Turning mail off forgets the choice.
- **The look back** (`looking_back.py`, job `people.look_back`): 100 emails a job, from the newest. The people, the
  contacts and the place reached (`people_lookbacks`) are written in one transaction, so one cut short is taken up where
  it was. `GET /api/people/looking-back` says how far each is, how many emails it read and people it added, and what
  went wrong; a failure waits longer each time.
- **Left out:** your own addresses, also those you send from; no-reply addresses by their name; mailing lists, and
  whoever's last 3 emails to you were all automatic (`List-Unsubscribe` or `Auto-Submitted`). Only `To` and `Cc` count,
  not `Bcc`. An email [Jess sent](mail-replies.md#in-your-mailbox) isn't one of yours.
- **The address is known**, `by_mail`. One nearly the same as a known one, or as yours, is a claim until you confirm it
  (`alike.py`): one sign added, left out, changed or moved, in the address or its domain, once look-alike characters are
  read as one. Of two known only by mail, the one you wrote to first stays known, in whatever order they are found.
  Writing to an address someone claimed is a person's doesn't make it theirs: whoever it is comes beside them.
- **The same person at two addresses** is one only when a contact of your account has both, or when you say so:
  `POST /api/people/{id}/join` moves the other's addresses, tasks, history and passages of [files](sources.md), and
  hours, company and rhythm where this one has none. Two pages become one, and the links follow. Undo parts them again.
  The same name never joins two people. The brain's [weekly tidying](brain.md#kept-in-order) joins two whose pages Jess
  wrote and are about one person, unless each has a known address the other hasn't; `moving.py` moves the rows for both.
- **The name** is as your contacts have it, or as the email's header says, so it counts as
  [someone else's words](outside-words.md) until you rename them. Joining two people keeps that with the name.

## When you last spoke

`contacts_made` (`history.py`) has one row for each email sent to an address or received from it, and for each meeting
that ended with it as a guest, with the ids of its thread and email, or of its calendar and event. Bookkeeping, so
Activity leaves it alone.

- **By address, not by person:** joining two people, or undoing it, moves no row, and a claimed address counts for
  nobody until you confirm it. An account that is removed leaves its rows.
- **Emails** come from new mail, and from the look back. An automatic one is no contact. An address you add gets the
  emails already found.
- **Meetings** come from [the copy of the calendars](calendars.md#the-calendar-copy) at each sync, on calendars you own:
  not one you declined, nor a guest who did. One canceled, moved or declined afterwards is taken back while the copy
  still covers it.
- **Last contact** is the latest row. **How long they usually take to answer** (`answering.py`) is the median, over
  their last 20 answers, from your first email they hadn't answered in a thread to their answer; nothing under 3
  answers.

## Keeping in touch

`people.keep_in_touch` gives a person a rhythm, in days (`keep_in_touch`, one each; `in_touch.py`). It counts from the
last contact, or from the day you chose it, and is due at 9:00 where you are.

- **When it is due**, the routine `people.in_touch`, turned on with your first rhythm, every 15 minutes and skipped when
  there is nothing to do, makes a follow-up with its reminder: "You were last in touch on 02/01/2027." It is in the
  space of their last task, else of the account you last spoke through, else your first.
- **Once:** nothing more comes while it is open. A contact closes it, with its card, and the next is counted from there.
  Closing it yourself counts as being in touch, as you may have called them. One Jess closes because you chose a longer
  rhythm doesn't: the next is still counted from the last contact.

## Known or claimed

An address (`contact_addresses`: `email`, `phone`, `slack`, `whatsapp` or `linkedin`) and a person's hours say who
claims them (`claimed_by`), or nothing once they are your word, or [an address you wrote to](#those-you-wrote-to), which
the API marks `by_mail` until you confirm it.

- **Only you make one known:** but for an address you wrote to, the commands that do are `only_yours`, so the command
  layer refuses them to Jess (`only_yours`), whatever run asks. What is read from outside goes through
  `people.claim_address` and `people.claim_hours`, which no route or run uses yet.
- **The day** (`said_on`, `hours_said_on` for a person's hours): when you gave or confirmed it, else when it was
  claimed; for a claim an email you sent makes, the day of that email. An address known only by mail has none, nor has
  anything from before migration 0093.
- **A claim counts for nothing:** the [check of a recipient](effects.md#is-it-really-them) treats its address as one you
  don't know, no recipient is [matched](effects.md#pages-of-the-brain) by one, and claimed hours are left out of
  planning. A run is told only that there are hours to confirm.
- **Confirming** hours takes the id of the claim you saw: a newer one has another id (`404 claim_not_found`). An address
  already known stays so when it is claimed again.

## When they can be reached

A person's `opening_hours`, in their own time zone. They count for an item only with "needs to reach them"
(`items.reach_people`, off at first), and then all its people's do: [when it can happen](scheduling.md) is where they
all meet your windows. Someone without hours limits nothing. When there is no time in common, `unmet` says it is a
`person`, and `people` names them with their hours; a [replan](replanning.md#replanning) keeps it with what didn't fit.

An item under another doesn't take its people from it.

## Names said in words

`naming.py`: "Marta" is Marta Silva while she is the only one whose name has it. A name nobody has, or several do, links
nobody.

- **[Sorting](captures.md):** the model gives the names said and whether the thing needs to reach them, and code finds
  who they are. The model isn't told whom you know. A name that is nobody's stays in the text. A task there already that
  is with someone keeps its people.
- **[Runs](runs.md), a chat's included:** `people_find`, `items_create` with `people`, and `items_set_people`, which
  changes nothing when a name isn't surely someone and answers who it may be. In a chat or a
  [routine's part](routines.md#what-a-part-may-do) alone, `people_propose_hours` asks with a card
  (`proposals.person_hours`), and your yes sets exactly those hours. `people_find` says when you last spoke,
  `people_history` gives the last contacts and how long they take to answer, and `people_keep_in_touch`, given to the
  same two, sets the rhythm.

## API

Under `/api`, each write with its undo:

| Route | Command |
| --- | --- |
| `GET`/`POST /people`, `GET`/`DELETE /people/{id}`, `PUT /people/{id}/name` | `people.add`; `people.delete` and `people.rename`, or `brain.delete_page` and `brain.rename_page` once they have a page |
| `POST /people/{id}/page`, `POST /people/{id}/join` | `people.start_page`, `people.join` |
| `GET /people/{id}/history` | none: the contacts, 50 at a time, `before` a moment, each with its email's subject or its event's name and its page at the provider, while Jess still has them |
| `PUT /people/{id}/keep-in-touch` | `people.keep_in_touch`: `every_days`, or null for no longer |
| `PUT /connections/{id}/people`, `GET /people/looking-back` | `connections.look_back`: how far back, and how far it is |
| `PUT /people/{id}/company` | `people.set_company` |
| `PUT`/`DELETE /people/{id}/hours` | `people.set_hours`, `people.remove_hours` |
| `POST /people/{id}/hours/confirm`, `DELETE /people/{id}/hours/claim` | `people.confirm_hours`, `people.remove_hours` |
| `POST /people/{id}/addresses`, `POST /companies/{id}/addresses` | `people.add_address` |
| `POST /addresses/{id}/confirm`, `DELETE /addresses/{id}` | `people.confirm_address`, `people.remove_address` |
| `GET`/`POST /companies`, `GET`/`DELETE /companies/{id}`, `PUT /companies/{id}/name` | `brain.create_page`, `brain.delete_page`, `brain.rename_page` |
| `PUT /items/{id}/people` | `items.set_people`: who it is with, and whether it needs to reach them |

Tests: `tests/test_people.py` (pages and people kept as one, claims, two of the same name), `tests/test_people_pages.py`
(whose page it is, two pages joined), `tests/test_people_from_mail.py` (who is added, going on after a cut, look-alikes,
joining), `tests/test_people_history.py` (meetings, answers, keeping in touch), `tests/test_people_hours.py` (a call
only where everyone can, over clock changes, and the reason it isn't planned), `tests/test_sorting.py` and
`tests/test_run_tools.py` (names).
