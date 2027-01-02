# The morning brief and the evening wrap

With the [return briefing](#the-return-briefing), three [routines](routines.md) Jess ships
([features §10](../spec/features/05-routines-and-daily-work.md);
`jess/commands/briefing/` for their parts, `jess/commands/routines/shipped.py` for the routines,
`jess/api/send_list.py`). Code picks and orders everything they show. A model words the first lines at most.

## How they come

- **There, and off:** `routines.ship` (actor Jess) adds them when the user is created, and from the worker's poll on an
  instance set up before. `routines.shipped` says which each is, so one is never there twice, and one you removed isn't
  added again.
- **On once their card is kept:** `POST /api/routines/keep-shipped` (`routines.keep_shipped`) turns on those that never
  were, but for the ones in `off`, and confirms the onboarding's step "Routines", as one undo. They need no try first,
  so `routines.tested_run_id` may be empty. An instance set up before gets the step on the card for something new.
- **When:** the brief at the start of your first window, the wrap when work ends. From then on they are changed as any
  routine.
- **Late:** the brief is useful until noon, the wrap until midnight. Past that, it is on the
  [missed card](time-engine.md#time-engine).
- **Off:** neither comes while everything is off, and what is about a space that is off is
  [left out](time-off.md#what-waits-while-you-are-off).
- **After what slipped:** at work's end `plan.slipped` looks for new times. The two wait for it and the job it queues
  (`Routine.holds_back`), three minutes at most.

## The parts

Each shows nothing when it has nothing. "Coming up", "To decide", "Waiting on others", the wrap's questions and the send
list leave out what an earlier part showed (`PartKind.only_new`).

| Brief | What |
| --- | --- |
| `brief.day` | the first thing, when to leave, conflicts, how much is planned |
| `brief.matters` | three at most, each with its next step: what would miss its due date, then the week's objectives, then by priority. None is done, dropped, waiting, held by another, or Jess's to do. A project and what is under it count as one |
| `brief.answers` | up to three emails that need an answer, people you know first; it opens the reply's card when it is written |
| `brief.decide` | cards to decide today |
| `brief.since` | since yesterday: what slipped and where it went, what came in, and what Jess did |
| `brief.waiting` | who hasn't answered an email by [when they were due to](mail-follow-ups.md), with the follow-up when it is written, and the tasks that wait whose day to chase has come |
| `brief.coming` | due dates of the next seven days that would be missed |

| Wrap | What |
| --- | --- |
| `wrap.done` | what got done, in order. [A task Jess finished](own-tasks.md) says so, with Undo |
| `wrap.began` | the work Jess [began by itself](work-offers.md) on your tasks, as you allow its kind, with Undo |
| `wrap.slipped` | what slipped, its new time, and the change set that Undo takes back |
| `wrap.no_notes` | [the meetings whose notes never came](after-meetings.md#when-they-dont-come), once |
| `wrap.questions` | cards to decide by tomorrow, and what is asked of the tasks that slipped |
| `wrap.send_list` | [the send list](#the-send-list) |
| `wrap.tomorrow` | the first thing, when to leave, and that a spending limit stops [the research before its tasks](task-research.md) |

- **Would miss its due date:** it is overdue, the last replan flagged it, or it is due within seven days with some of
  its work not planned before then.
- **How long it took:** with three tasks done or more, up to three rows, never all, have `asks: "took"`: the longest
  that have an estimate. `POST /api/items/{id}/took` (`items.took`) keeps `quicker`, `about_right` or `longer` on the
  task (409 `not_done` before it is done). [The next night](scheduling.md#what-is-learned) learns from it.
- **A day with nothing** planned, done, slipped or begun by Jess, and no notes to say that they never came, is one line
  in the wrap, `silent`, with no notification. A calendar that can't be read isn't such a day, nor one before a day
  whose research a spending limit stops. The built-in parts aren't asked, so an open question or a message to send isn't
  shown that evening. The parts of your own still run.
- **The wrap's day** ends at 04:00, for work that ends past midnight. All its parts take it from `briefing/evening.py`:
  at midnight, tomorrow is the day that just began.

## What they say

- **The notification** counts what the parts show, in code (`routines/result.py`): "Two done, three slipped. One
  question.". It never has a word of someone else's. When nothing it shows is counted, it says "It's ready."
- **The first lines** may hold no date, time, number or amount that no row says (`routines/facts.py`): asked again once,
  then the routine has no lines. A fact in words, such as an invented weekday, isn't caught by code. The
  [model benchmark](../guides/model-benchmark.md)'s `briefings` job has invented days in three languages for that.
- **Without a model,** both come on time with their rows.

## The send list

The messages only you can send: a message [handed to you for WhatsApp](mail-replies.md), and a draft in an account Jess
doesn't send from, while its mail is connected.

- **One leaves for good** once opened to send, or skipped: `POST /api/send-list/{decision_id}/leave` (`send_list.leave`)
  keeps it in `send_list_left`. A WhatsApp message's card is answered with it. A draft's stays in the Inbox until the
  mailbox says what became of it.
- **In the wrap, or at its own time:** `PUT /api/send-list/time` (`send_list.set_time`) makes it a check-in of its own,
  on at once, and turns the wrap's part off. With no time it goes back (409 `no_wrap` when you removed the wrap).
- `GET /api/send-list` gives the messages, the oldest first, and its own routine if it has one.

## The return briefing

`return_briefing` comes in place of the brief on the first morning you are back from [time off](time-off.md), and on no
other day (`jess/commands/routines/returning.py`, pure).

- **When:** the first time of its schedule, the start of your first window, once the time off of a space is over. After
  time off work, that is the first day with a window for work: Monday, not Saturday. What ended before the same morning
  is one briefing. Turned off, paused or with no part left, the brief comes as usual.
- **Of what:** the spaces you are back in, since the first of them went off. What is about no space is there once
  everything had been off at the same time.

| Part (`jess/commands/briefing/returning.py`) | What |
| --- | --- |
| `return.needs_you` | the open cards with a time to decide by and the failures, the soonest first; the invitations to come that nobody answered; the emails that need an answer |
| `return.waited` | what was prepared or asked with no hurry; then each approval that expired meanwhile: "Expired, so I did nothing" |
| `return.happened` | the tasks Jess finished, what else it did, what came in, and how many emails were sorted |

Ten rows of each sort at most, then how many more there are. Emails to answer stop at ten, and what came in and what
else Jess did at the last five, with no count of the rest. Code picks and orders them, so it is whole without a model.

## Tests

`tests/test_while_off.py` (the return briefing), `tests/test_brief.py`, `tests/test_wrap.py` and
`tests/test_send_list.py`, on `tests/briefing_desk.py`;
`tests/test_brief_security.py` (a subject that gives orders to a model that obeys).

Their screens are [Today's](web-today.md#the-morning-brief-and-the-evening-wrap).

**Not yet:** weather and news (M14).
