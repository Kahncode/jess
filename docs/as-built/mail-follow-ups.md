# Following up on emails

Nothing you wait for is forgotten, and nothing is chased too early (features §3, §8, §13; tech §3.3, §5.1; D143;
migration 0075; `jess/commands/mail_follow_ups/`), in the API, with a line in Automations. The email that asks again
uses [the Inbox's approval](web-today.md#mail-in-the-inbox). What reads the mailbox: [Mail](mail.md). What writes and
sends: [Writing and sending emails](mail-replies.md).

## What is followed

`following.py`, a row in `mail_follows` for each.

- **An email of yours that asks for something** (`asking.py`, job `mail.asks_run`): the last one of a thread, sent in
  the last 3 days. One typed answer of a model, from a tainted run with no tools, says whether something has to come
  back. One that seems to give orders asks for nothing. A follow-up that Jess sent is followed with no model.
- **"Jess: follow"** on a thread follows it, whatever it says. **"Jess: manage"** does too, and
  [every reply](#a-managed-thread) is written. The labels are read with the mailbox, whenever something changed in it.
  Taking one off stops it.
- **A task that waits on someone** (`waits.py`), when code finds where to ask again: an address in "who", or a person
  you know by that name with an address you confirmed, and the thread the task came from if they wrote in it. Otherwise
  nothing is asked again. Several tasks may wait on one thread: it is asked again as one, on the first of their days,
  for all whose day came, and an answer there ends every one of those waits. A new email leaves from the account of the
  task's space, or the only one there is.

Each shows as one line in Automations (`views.py`, kind `follow_up`, with `follow_id`), and nowhere else, until it is
time. It has no pause of its own: its label, its task or its space stops it.

## Until when

`standing.py` works it out each time from the emails, the tasks and the pauses, and counts nothing down. After an
outage, what is due comes once.

- **Since** your last email in the thread, or since the wait or the label when it came after the last answer.
- **For** as long as that person [usually takes](people.md), a day at least, and a week when that isn't known. With
  several people, the slowest counts. A task waits until 09:00 of its day to chase, and as long as usual after an email
  you sent since it began to wait.
- **An automatic answer isn't one.** When it says the day they are back, read as the email is [sorted](mail-sorting.md),
  the wait lasts until 09:00 the day after. A day more than 60 days away is ignored. One that just came is sorted first.
- **Held** while Jess is paused on a task of the thread, or while the space of the account or the task is paused.
  **Dropped** with every task of the thread. An open card closes, and once the pause ends it is asked again.

## Asking again

`routine.py`, the routine `mail.follow_up`, every 15 minutes, skipped when there is nothing to do. It turns itself on
once a mailbox was read whole; turned off afterwards, it stays off. `chasing.py`, job `mail.chase_run`, one run for
each.

- **The mailbox itself is read** just before writing, and again just before the card. An answer Jess hadn't found yet
  leaves no card and no draft. One that comes later closes the card, and takes the draft away unless you edited it. A
  run cut short before its card, as when the mailbox can't be read, leaves no draft either, and it is tried again.
- **One card,** always, whatever your rules say (`Declared.asks`), with no "Don't ask again": send, change, or "Wait a
  week". Where the account only has drafts, it opens in Gmail.
- **Once each time:** a thread is asked again only after another email of yours, once the week you said is over, or for
  a task that began to wait, or whose day to chase came, since. A card that ended without an answer isn't raised again.
- **Never beside a draft of Jess's** that waits for you in the same thread.

## A managed thread

The question "Write a reply?" isn't asked, and the last email is answered however old it is. Who it may be sent to is
decided as for any reply: the run is tainted, so without your yes only rules naming every recipient let it out
([sending](mail-replies.md#sending)).

## What ends by itself

- **A wait** (`answers.py`, the command `mail.end_wait`): the task goes back to the status it had, and a card says who
  answered: Done, or keep it open. It is looked at once, as the answer is found, so your undo stays.
- **A task to answer an email** (`closing.py`, the command `mail.close_answered`) is done once your own email is in its
  thread, sent after the task was made. It is told in Activity, with Undo. Only a task whose email asked for an answer
  and nothing else, which the sorting says as `answers`. Not one that waits, repeats, has open tasks under it, or on
  which Jess is paused. An email a rule let Jess send without your yes doesn't count.
- **An event that ended** closes nothing.

## "A reply arrived on this thread"

`condition.py`, the condition `mail.replied`, for [reminders and follow-ups](time-engine.md#reminders-and-conditions):
`{"kind": "mail.replied", "connection_id": …, "thread_id": …}`. It is kept by the account's id and the thread's, and
checked every minute in what the mailbox's reads kept. An automatic answer doesn't fire it. The day they are back moves
its deadline, never earlier (`conditions.move_deadline`). While the mailbox can't be read, the line says so and the
deadline holds.

## Tests

`tests/test_mail_follow_ups.py` (from your email to the card, the waits, the labels and what closes) and
`tests/test_reply_conditions.py`.
