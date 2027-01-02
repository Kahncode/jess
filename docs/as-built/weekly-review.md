# The weekly review

Once a week, Jess has everything ready, you answer what only you can, and the next week is planned
([features §10](../spec/features/05-routines-and-daily-work.md), [tech §3.13](../spec/technical/03-time.md), D125;
`jess/commands/reviews/`, `jess/api/reviews.py`, `jess/tools/reviews.py`; migrations 0097 and 0132). It is a
[routine Jess ships](routines.md#those-jess-ships), which you answer: its time, its parts and your own parts among them
are changed on its page in Automations.

## Which week, and when

- **It comes** two hours before your last work window of the week ends, until you set a time.
- **The week it plans** is settled as it opens (`weeks.py`), so doing it days later changes nothing. One that follows
  your work week plans the week after it. One at a time you set, or opened by you, plans the nearest: from the middle of
  a week on, the next one. Weeks start on the day your formats say, a Sunday too.
- **One for each week** (`reviews`, of the kind `weekly`; [the goals review](goals-review.md) is the other kind):
  `open`, `done`, `skipped`, or `replaced`. The next one replaces one still open only when its own time comes: running
  the routine yourself, or opening it in a chat, gives the open one. Trying the routine only shows its parts.

## The card

`reviews.weekly`, in the Inbox under This week from the review's time until its end. Start the review and Later leave it
there. Skip this week ends the review for that week, as `POST /api/reviews/{id}/skip` does; undone, both are back.

## What is in it

`GET /api/reviews/latest` is the open one, or else the last; `/{id}` any. What it shows is worked out when read. Every
write is refused once it ended (409 `review_over`), and answers with the review as it is after it, but for where you
stopped (nothing) and the plan (its run).

- **Where you stopped:** `at_part_id`, one of its `parts`, set by `PUT /{id}/at`, for any device. A part of your own is
  a chat ([routines](routines.md#a-run)).
- **Last week** (`last_week.py`): each objective is `done` when it was finished; `partly_done` when a task under it was
  done that week, one of its times was, or you started it or wrote on it; else `not_touched`. With it, what shows it:
  the tasks done and left, when you worked on it, and the times it had (`planned`), which only show a plan.
  `PUT /{id}/last-week/{item_id}` keeps your word instead (`week_objectives.said`). A task you say is done is finished,
  and one you say isn't is open again; one with open tasks under it, or that repeats, only has your word.
- **Your other goals** (`other_goals.py`, `goals` in the review): each goal that is in no other, with
  [its number](goals.md), at its `review_rhythm`, every week when it has none. Which ones is settled as it opens, and
  one you skip doesn't count. A goal for the year is [the goals review's](goals-review.md), and so are the quarter's
  objectives while you have one.
- **Loose ends** (`loose_ends.py`, `asking.py`), found once as it opens (`review_questions`); one that settled itself
  since isn't asked. `POST /{id}/questions/{question_id}` answers one, once (409 `answered_already`) until that is
  undone:
  - **a project with nothing left to do** that isn't done, three at most, those you said could wait last time after the
    others: `wait`, `step` (which adds one) or `done`;
  - **something [you never get to](slow-burn.md):** as many as you take on in a week, while fewer than you want under
    way are. `next_week` suggests it with the objectives, `not_next_week` counts it as passed over, `leave_alone` ends
    it. Not answered, it is passed over when you end the review as done, not when you skip it. `prepared` says
    [what Jess made ready on it and what is left for you](slow-burn.md#what-jess-prepares) (`prepared.py`), here and
    when it is asked what is in the way;
  - **a number only you know** (`numbers.py`), of any open goal with an `asked` measure, when its rhythm says so since
    you last said it, or since a review you finished last asked: `said`, with its `value`, which is
    [a reading](goals.md#where-the-number-comes-from), or `wait`. An objective that serves a goal with the same number
    is asked about once, and the answer is a reading of both;
  - **passed over three times,** it is asked what is in the way instead: `first_step` (which adds it), `avoiding`,
    `something_else` or `leave_alone`. Its count then starts again.
- **Next week's objectives** (`next_week.py`): those chosen, and what is suggested, with why: `not_done`, all of them;
  then ten at most, `you_said` (at the loose ends), `due` by the end of that week or at risk, and the next steps of a
  `goal`, those of [goals that are behind](goals.md#how-it-goes) first, and of a `project`.
  - Something is suggested once, never with what it is in.
  - Beside them, what is left of those kept and of those suggested, against the time your windows have left (`free_min`,
    none while a calendar can't be read or without windows).
  - `POST /{id}/objectives` chooses the `kept`; the `left` are kept in `review_left_out` and not suggested at the next
    review, nor what they are in or what is under them, unless you say so there.
- **Plan my week** (`planning.py`): `POST /{id}/plan` is a [replan asked for that week](replanning.md#replanning).
  `plan` in the review has its run, or why it was refused, such as a calendar that can't be read, and what didn't fit
  with its ways out. Undo of its change set takes the whole plan back. Nothing is chosen or planned before you say so.
- **Its end:** `POST /{id}/done`, whatever was settled, or `/skip`. Undone, it is open again with its card.

## The 30 minutes

As long as the routine's `length_min` says, 30 unless you change it. An event in the Jess calendar at the review's next
time (`keeping_time.py`, job `reviews.keep_time`, table `review_times`), queued when the routine, your hours or the Jess
calendar change, after each review, and after a sync that finds it elsewhere.

- **Moved in Google,** the review moves with it, that time alone. To a time it can't have, such as one that passed, the
  event goes back.
- **Moved in Jess,** its event follows. Paused, off or with every part off, it has none.
- **Deleted in Google,** or undone in Activity, it isn't written again for that review, which still comes. Skip that one
  and undo the skip, and the time kept meanwhile for the one after goes, until it is next.
- **The planner leaves it free,** as any event of yours.

## In a chat

"Weekly review" opens it with `review_open`, before its time if need be, and what you settle there is in the same
review: `review_correct`, `review_answer`, `review_keep_objectives`, `review_plan`, `review_end`. Only a chat has them
([the table of runs](runs.md#the-table-of-runs)).

## While a space is off

An open review [leaves out](time-off.md#what-waits-while-you-are-off) what is about that space, and asks nothing
of it. With everything off, nothing is left out. One that ended shows all that was in it.

## Tests

`tests/test_weekly_review.py`, `tests/test_weekly_review_goals.py`, `tests/test_shipped_review.py` and
`tests/test_review_time.py`, at the times a test says (`tests/review_desk.py`).

Its page is [the web app's](web-today.md#the-weekly-review), at `/review`.

**Not yet:** a screen of their own for your other goals (M16): they are shown as rows.
