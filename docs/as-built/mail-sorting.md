# Sorting new mail

Which emails need you, and what each calls for (features §14; tech §5.1, §1.3; D120, D134, D144, D148; migrations 0064,
0070 and 0080; `jess/commands/mail_sorting/`), in the API, [the Inbox](web-today.md#mail-in-the-inbox) and
[Automations](web-brain.md#automations). An email that calls for a reply can have
[one written](mail-replies.md#whether-jess-writes), and a meeting the emails settled [its event](#agreed-meetings). What
you wait for is [followed](mail-follow-ups.md). How the emails are found: [Mail](mail.md).

## The routine

- **"Sort new mail"** (`mail.sort`, `routine.py`) runs every 15 minutes and starts one [run](runs.md) for each account
  with something to do, one at a time for an account. It turns itself on once a mailbox was read whole. The worker's
  loop over the calendars tries it; turned off afterwards, it stays off.
- **With nothing to do it is skipped**, and no model is called. Its marker says so only when no email waits, none is to
  be filed, no daily card is due, and no warning waits for the next day.
- **An account just connected** starts with the 14 days its first read finds.
- **Once:** an email has one row in `sorted_emails`, written in the same transaction as what came of it. A run cut short
  leaves each email either sorted or still to sort. What a spending limit, a failure or a restart held back waits, and
  the next time takes it up.
- **What it costs** is charged to the routine, so its own limit holds it too.

## Reading

`sorting_run.py`, by the [reader](outside-words.md): a tainted run of the kind `model`, with no tools and no grant, on
the model for `classifier`.

- **In a call:** up to 10 emails, each cut to the first 6,000 characters of its text, with who wrote it and its subject.
  A run reads 100 at most, the oldest first; the next one goes on. Each is checked for orders to Jess, as exactly what
  the model would read.
- **Beside them:** the day, your language, how to work with you, the core facts, [what you corrected](#learning), and
  the names of your own labels when the account allows labelling.
- **The answer** (`reading.py`), for each email: whether it needs you, what it calls for (`reply`, `task`, `meeting`,
  `arrived`, several, or none), the things to do with their day and length, and for each whether an answer to the email
  is [all there is to do](mail-follow-ups.md#what-ends-by-itself) (`answers`), whether it proposes a time to meet,
  whether it is about several matters, which raises the card [`Go through "…" for you?`](sources.md#going-through-it),
  for an automatic answer the day whoever is away is back (`back_on`), and whether it could be archived or labelled.
  - Code acts on nothing else.
- **An answer that doesn't hold twice, or a request the model refuses** (too long, against its provider's rules), the
  check for orders included, has the emails read one by one. One that still fails alone is `unreadable`, and holds no
  other back. One deleted or moved to Spam since is `gone`. An email you sent is never sorted.
- **Its text goes to no table.** What is kept is what came of it, the titles and notes of the tasks found included.

## Learning

"It matters" and "It doesn't matter" (`learning.py`, the command `mail.correct`, table `mail_corrections`) are yours
alone, and undone as any change. Saying again what Jess had said takes the correction back. The next sorting is given up
to five of each sender's first, the latest first, then the closest: the same domain, then words both subjects have. The
closest stop at 40 in all; a sender's own are never cut.

A correction keeps the sender and the subject. It goes with the account when you remove it, and comes back if you undo
that.

## The daily card

`daily.py`, kind `mail.day`: after 17:00 where you are, once nothing waits to be sorted, one card shows the emails of
the last 24 hours in two groups, those for you and the rest. Each is corrected on its own; the answers are "All right"
and "Stop asking". Beside them, your latest word on each of the last five senders you corrected. A day without mail has
no card, nor has one whose mail is still waiting to be sorted at 5:00 the next morning. A card you leave ends when the
next is due.

It stops after "Stop asking", or once the last five cards had nothing corrected within their day, answered or not. That
is read from the cards, so undoing "Stop asking" starts it again, and a correction made later in the list doesn't.

## Tasks found

They are proposed on one card for each thread (`proposing.py`, the command `mail.propose`), through the
[captures' rules](captures.md#from-outside): the thread is a capture of the source `mail`, sorted from the start and
with no text. Nothing is added before your yes, but new tasks once you allowed
[adding from your mail without asking](captures.md#adding-without-asking). A later email of the thread adds to the same
card, and a title its thread had already isn't proposed again.

## Agreed meetings

`jess/commands/mail_meetings/` (features §14), in the same run: a meeting the emails settled, with no event for it, is
one approval card with the event and its [invitation](effects.md#guests).

- **Which threads:** one whose new email settles a time, or where you wrote back after an email that proposed one. Each
  has one row in `mail_meetings`, 20 are looked at in a run.
- **Read once more, whole,** by one typed call with no tools (`agreed-meeting.md`): the day, the time, the place, the
  length and the time zone the emails name, and what they leave unclear. The guests are those of the last email, but you
  and machines.
- **When it is** is worked out by code, in the zone named or yours. The length is the emails', else the usual one of
  your past meetings with all of them, from two on, else an hour.
- **What is unclear is asked,** one thing on each card (`mail.meeting`), never guessed. So is a time the clocks skip or
  show twice that day. A day and a time are asked in the zone the emails name, which the card says, else on your clock.
  Your answer stays on the card, and a run starts at once to read it.
- **No card before the calendars say so:** each account's main calendar must have been read since the thread's last
  email. An event with one of them at that time, or one of yours without guests that starts then, is the meeting.
- **Beside the card,** the words that settled it: `email_id` of what is `beside` it is the thread's last email then,
  read from the mailbox by `GET /api/mail/emails/{id}` as plain text, and kept nowhere (`409 mail_unread` when it can't
  be read). `meeting` is what was checked (`jess/commands/effects/agreed.py`): whether that time is free in the copy of
  every calendar, Jess's own blocks aside, null unless all of them are read; and the length, with where it comes from
  (`mail_meetings.length_from`).
- **An invitation that comes meanwhile** closes the card or the question after the next sync (`mail.close_meeting`), as
  does a thread that settles something else, calls the meeting off or can't be read any more.
- **Not done:** a meeting moved by email gets a card for the new time, and the event at the old one stays.
- **Tests:** `tests/test_mail_meetings.py`.

## Archiving and labelling

`filing.py`: two [effects](effects.md), `mail.archive` and `mail.label`, only for an account where you turned labelling
and archiving on. Without it, the model isn't told of any label, and nothing is kept to file.

- **Asked** at most once between two evenings (17:00), all of an account's emails together, up to 100, with one card for
  archiving and one for each of three labels at most.
- **Where a rule of yours allows it**, it is done as the emails are sorted. The other of the two, with no rule, is still
  asked: each has its own mark (`archive_asked_at`, `label_asked_at`).
- **An email you said matters** is never archived, also when you say so after the card came: a yes leaves it out. Each
  of the two is asked once for an email.

## Orders to Jess

An email that seems to give Jess orders is `held_back`: no other model reads it, and nothing is taken from it.

- **From someone you know**, that is you wrote to them or confirmed their address, its [warning](outside-words.md) comes
  at once, on a card of its own.
- **From anyone else**, all those of a day share one card, `injection.strangers`
  (`jess/commands/injection/strangers.py`). One that comes once you answered it is held back until the next day's card:
  never two in a day, and none dropped without a word. Two accounts sorted at once take turns at it.
- **Read anyway**, one alone (`mail.read_anyway`), or all of them by the card's answer `read`, which the Inbox doesn't
  draw, an email is sorted at the next run, still marked as someone else's words.

## API

- `GET /api/mail/sorted`: what came of each email, the newest first, with `before` and `limit`: whether it needs you as
  it stands, what you corrected, what it calls for, the review of its thread's tasks (`capture_id`), and whether Jess's
  reply is ready or sent (`reply`).
- `PUT /api/mail/sorted/{email_id}/correction`: `matters`, true or false.
- `POST /api/mail/sorted/{email_id}/read-anyway`.

## Tests

`tests/test_mail_sorting.py` (what is read, given and kept, once), `tests/test_mail_sorting_cards.py` (the daily card,
the tasks proposed, filing) and `tests/test_mail_sorting_orders.py` (orders from people you know and from strangers, and
a model that obeys them). How well models do it: the job `mail` of the [model benchmark](../guides/model-benchmark.md).
