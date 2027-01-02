# The goals review

Every three months, you look at your goals for the year and set the next quarter's objectives
([features §10](../spec/features/05-routines-and-daily-work.md), [tech §3.13](../spec/technical/03-time.md), D208;
`jess/commands/reviews/goals/`, `jess/api/goals_reviews.py`, `jess/tools/goals_reviews.py`; migration 0132). It is a
review like [the weekly one](weekly-review.md), in the same table (`reviews`, by `kind`): its card, its time in the
calendar, where you stopped, its questions, done and skip are the same code. In the API and in a chat.

## Which goals

- **A goal for the year** has a time box of about a year (350 to 380 days), whenever it starts. An objective for the
  quarter has one of about three months (80 to 100 days).
- **Without an open goal for the year, it doesn't come:** no next time, no event, and its page says it waits
  (`waits_for_goal`). Adding one, or an undo that brings one back, turns its next time on, in the same change set
  (`coming.py`).
- **Your other goals** come in [the weekly review](weekly-review.md#what-is-in-it), and never here.

## Which quarter, and when

- **It comes** when work starts on the first work day of the quarter's last week, with 2 hours in the Jess calendar. The
  last week is the one that holds the quarter's last day, as your formats start a week; when no day of it in the quarter
  has work, the week before. Without any window for work, the first day with a window counts. Its time, rhythm, length
  and parts are changed on [its page](routines.md), as any routine's.
- **The quarters** are settled as it opens (`quarters.py`): it sets the one that starts nearest, and looks back on the
  one before. So it can be done a few weeks late.
- **One for each quarter.** The next one replaces one still open.

## What is in it

`GET /api/goals-reviews/latest` is the open one, or else the last; `/{id}` any. Every write is refused once it ended
(409 `review_over`), and answers with the review as it is after it.

- **Your year** (`year`): each goal for the year with [its number](goals.md), where it should be, and its key results.
- **Last quarter** (`objectives`): each objective is `reached` when its number met its target, or when you finished it;
  `partly_reached` when it is past its start, or one of its key results was reached; else `not_reached`. With it, what
  shows it. `PUT /{id}/last-quarter/{item_id}` puts your word in the place of that, and `found` still says what the
  number does. One you say is reached is finished, and one you say isn't is open again; one with open tasks under it
  only has your word. One not reached that you keep for the next quarter stays here, as it went.
- **What stalled** (`stalled.py`): one question for each goal nothing serves, each goal behind, and each key result
  whose number didn't move in the quarter. `POST /{id}/questions/{question_id}` answers it: `wait`, `step`, which adds
  one, or `give_up`, which drops the goal or the key result. A goal whose year is over isn't asked about: it ends in
  this review.
- **Next quarter's objectives** (`next_quarter.py`): those not reached, or only in part, all of them and first.
  - Then, for each goal for the year, its part of the way by the end of that quarter, in a straight line from where it
    is: by its own measure, else by those of its key results, else a project to finish: ten of these at most.
  - Code finds them all.
  - `POST /{id}/next-quarter` takes those `kept`, those `left`, and your own (`added`). Each becomes an objective with
    the quarter as its time box, linked to the goal it serves (`serves`), with its measure.
  - A suggestion made from someone else's words is `untrusted`: it taints the chat that reads it, and the objective made
    from it.
- **The end of a year** (`closing.py`): `POST /{id}/year/{item_id}` ends a goal whose year is over by the end of the
  last quarter (`is_over`; else 409 `not_over`), in any review, as a year may start in September, with how it went, and
  sets the one that comes `after` it, with its measure, for the first year after it that isn't over yet.
  - `POST /{id}/next-year` adds another for the next calendar year, only in the review that sets its first quarter
    (`closes_the_year`; else 409 `not_the_last`).
  - What was still to do for the old goal moves to the one after it, or goes on by itself; its key results end with it.
    Ending the goal is refused when something would then, once all of it has moved,
    [wait for itself](commands.md#what-blocks-an-item).
- **Its end:** `POST /{id}/done` also ends the goals whose year is over that you said nothing of, as their numbers have
  them, but for those of a space that is [off](time-off.md#what-waits-while-you-are-off), which wait for the next
  review. `/skip` ends none. Undone, all is back, with its card.

No model judges whether a goal was reached.

## In a chat

"Goals review" opens it with `goals_review_open`, before its time if need be. What you settle there is in the same
review: `goals_review_say`, `goals_review_keep`, `goals_review_end_goal`, `goals_review_add_goal`, and the weekly
review's `review_answer` and `review_end`. Only a chat has them.

## Tests

`tests/test_goals_review.py`, and someone else's words in it in `tests/test_goals_review_outside.py`. When a quarter's
last week is, in `tests/test_routine_schedule.py`.

**Not yet:** its screens (M16). Its card in the Inbox is the one of any choice.
