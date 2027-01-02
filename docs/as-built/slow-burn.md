# What you never get to

The tasks and projects of yours that nothing happened to for 4 weeks
([features §11](../spec/features/05-routines-and-daily-work.md), [tech §3.13](../spec/technical/03-time.md), D158;
`jess/commands/slow_burn/`, `jess/api/slow_burn.py`; migrations 0084 and 0123). On screen: what you left alone, on its
page, and the settings, on the weekly review's page in Automations.

## What is found

`GET /api/slow-burn` works it out when read, in a fixed number of queries (`finding.py`, `touches.py`).

- **Yours:** an open, confirmed task or project, for you or together, in a space it is on for. Left out: what waits, is
  blocked, is set aside or has Jess paused, with all that is in it; what repeats, which comes back at its own times; and
  what you moved to a later week, until then.
- **Nothing for 4 weeks:** the last of these is older than that. It was added; you edited it, its labels, its people or
  its wait; you started it or wrote in its log; it, or one of its times, was done; it was chosen for a week, until that
  week ends; it had a time, one to come or one that passed. What Jess changes isn't an edit of yours, nor is passing it
  over, and what its work on a task adds under it is nothing that happened to it.
- **A project is found once,** for all that is in it: what happened to anything under it happened to it too. When
  something did, what is left in it is looked at by itself. What a project is chosen or planned for counts for its
  tasks.
- **Each one says why and since when:** `last` (`added`, `edited`, `worked_on`, `chosen`, `planned`) and `since`,
  whether it ever had a time (`was_planned`), its first due date with when to start for it (`start_by`), what is left of
  it in minutes, how often it was passed over, and `step`, its [next step](next-step.md) among those that are yours and
  not left alone. A project with tasks left but none you can do now is not found; one whose tasks are all done is, with
  no step.
- **The best candidate first,** by points: one for each 4 weeks it waited, 6 at most; 3 for urgent, 2 for high, 1 for
  medium; 3 when it must be started within 4 weeks to be done by its due date, at two hours a week. Then the oldest.

## What Jess prepares

The rule of [work Jess offers](work-offers.md) holds here too (D196). Only when a task is looked at, and what becomes of
the rest, is different.

- **The week's look** (`preparing.py`): the routine `slow_burn.prepare`, Sundays at 03:00 [where you are](trips.md), so
  that what comes of it is there at the weekly review. It turns on by itself once there is something in a space it is on
  for and a key for the models. It takes the best candidates, three at most, each itself or its next step, and has them
  looked at again in the same words (`work_looks.never_at`). The look is told that you never get to it.
- **Once for each time it went quiet.** Left out: what has an offer you haven't answered, what you refused, what Jess is
  on, what [something holds](own-tasks.md#what-holds-it), and the steps left for you.
- **Then as for any task:** a kind you allow begins, another is offered on one card, and what you said no to gets
  nothing. The work is a background run, after the chats' and the routines', and waits at the spending limits.
- **What is left for you** (`leaving.py`, `slow_burn.leave_steps`): the run ends as `done` with `left`, what only you
  can do, each with its minutes.
  - Code adds them as tasks of yours under it (origin `jess_left`), so its next step and its length are those of your
    part: a length it had becomes their sum. They are in the run's change set, with its Undo.
  - No work is offered on them, and they don't keep Jess from doing the work again when you say it isn't right: the run
    is told which steps are its earlier ones, to give again those that still apply, and the new steps then take their
    place.
  - When you got to the task meanwhile, or asked for the work yourself in a chat, what is left is only a note on it.
- **Said in the [weekly review](weekly-review.md#what-is-in-it)**, on its loose end, with no card of its own. Work that
  needs your answer, or that Jess couldn't do, has [its card](own-tasks.md#how-it-ends) as any other.

## Settings and answers

- **Per space:** `GET /api/slow-burn/spaces`, and `PUT /api/slow-burn/spaces/{id}` (`slow_burn.turn`). A new space named
  Personal, as the onboarding offers it, starts on. Any other starts off: nothing else says whether a space is work.
- **How many:** `slow_burn_a_week` (1 at first) and `slow_burn_under_way` (2 at most at first), 1 to 7 each, with the
  other settings (`PATCH /api/settings`).
- **Passed over:** `slow_burn.pass_over` counts it on the item, in the table `slow_burn`.
- **Leave it alone:** `POST /api/items/{id}/leave-alone` (`slow_burn.leave_alone`): it is never found again, nor
  anything in it, and Jess offers no work on it: an offer still open goes. Undo takes that back, and so does
  `POST /api/items/{id}/bring-up-again` (`slow_burn.bring_up_again`), which starts its count again. Its page says it is
  left alone, with Bring it up again (`page/left-alone.tsx`).

## Tests

`tests/test_slow_burn.py`, and `tests/test_slow_burn_prepared.py` for what Jess prepares;
`web/src/routes/projects/next-step.test.tsx`.

The [weekly review](weekly-review.md#what-is-in-it) brings one up, keeps to how many, counts it as passed over, and asks
what is in the way after three.
