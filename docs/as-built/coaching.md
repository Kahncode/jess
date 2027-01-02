# Coaching

What the numbers of your weeks show, and at most one thing to try in the next ([features §9c](../spec/features/04-delegation.md), [tech §3.13](../spec/technical/03-time.md), D203; `jess/commands/coaching/`, `jess/api/coaching.py`, `jess/tools/coaching.py`; migration 0132). It is a built-in part of a routine, `coaching`: in [the weekly review](weekly-review.md) before "Plan my week" to start with, and in any other routine, moved or off, as any part. It has no card and no notification.

## What is said

Code counts it (`seen.py`, from what [each night keeps](scheduling.md#what-is-learned), up to yesterday, without the days left out), as rows with their days. Each needs enough cases; with none, the part isn't shown.

| Row | Over | Said from |
| --- | --- | --- |
| planned tasks done | 7 days | 5 planned, fewer than three in four done |
| planned tasks pushed out by events | 7 days | 3 |
| days over your daily limit, with meetings and breaks | 7 days | 2 days, by 15 min or more. Only days your calendars tell, and never without a limit |
| a kind of work, or a project, longer than said | 28 days | 4 tasks, a quarter longer. One you only ticked tells half as much, so 6 of those |
| the weekday, and the kind of work, that slips most | 28 days | 6 cases, 4 slipped, half of them, and more than the rest by 15 points. What an event pushed out isn't counted |
| goals [behind](goals.md#how-it-goes), 2 at most | now | begun a week ago or more |

## Its words

One typed answer of a model (`wording.py`, job `coaching.run`), in a run of kind `model` with no tool and no command: one to four lines, and the number of the question to ask, if any. It has the rows, the questions code made, [how to work with you](agreement.md), the core facts and the [skill](skills.md) `coaching`, whose example is checked first. A number, a date or a time that no row says is refused, as in [a routine's first lines](routines.md). When it fails, for any reason, the rows are there alone.

## What to try

`trying.py` makes each question, its words and what its yes does: fewer tasks on the weekday or of the kind of work that slips, as many as got done; your daily limit, held to for a week when it is only followed when possible; or the next step of a goal that is behind, as an objective. Lengths ask nothing, since [the plan corrects them](scheduling.md#what-is-learned). One you have a limit for already isn't asked.

- **The question** is in what the part showed (`question` of a part, table `coaching_questions`), for one week: the one the review plans, or else the nearest ahead.
- **`POST /api/coaching/questions/{id}`** with `yes`. A yes adds [a day's limit for that week alone](scheduling.md), broken only with your yes, or chooses the objective, in the change set of the answer: one undo takes both back, and it is asked again. 409 `answered_already`, or `week_over`.
- **Only you answer:** no run may run `coaching.answer` (D93).

## In a chat

"Coach me" gives the same by `coaching_read`, in a run of its own. There, a yes to a limit is a card (`rules_propose_add`), and an objective is chosen as you say (`objectives_choose`).

## Instances set up before

`routines.add_coaching` puts it in a weekly review whose parts are still those it came with, once. In one you changed, it is among the parts to add on its page; one you take out isn't added again.

## Tests

`tests/test_coaching.py`, and `tests/test_shipped_review.py` for instances set up before.

**Not yet:** the screen of its question and its words.
