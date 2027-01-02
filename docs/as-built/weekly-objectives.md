# Weekly objectives, as built

Items chosen for a week, apart from their due date (features §7, tech §3.5, D83; migration 0035): `jess/commands/objectives/`, and the Week's [Objectives tab](#the-objectives-tab). A [replan](scheduling.md#replanning) places them before the rest, after what would miss its due date.

- **What is kept:** `week_objectives`, one row per item and week, with the week's first day and whether its suggestion was dismissed. No command writes the item, so its due date and time box stay. Past weeks' rows stay.
- **The first day of the week** (`weeks.py`) follows the region override, else the locale the app reported: Monday, or for some regions Sunday, Saturday or Friday, as browsers have it. Two first days at most three days apart are the same week, in every read and in the table's unique index, so changing the formats moves no choice and makes no second one. Addresses take the week by its first day as the device shows it (422 for a Tuesday, Wednesday or Thursday), and answer it in the settings' formats.
- **A week:** `GET /api/weeks/{week}/objectives`, any week, a coming one included. `objectives`, in the order they were chosen, without the dropped ones: the item as lists show it (its due date, length and tasks done and in total), its parent, how many weeks it was chosen for up to this one, its state (`not_planned`, `to_do`, `done`) and `planned`, the week's blocks of the item and of the open tasks under it, travel left out. A repeating item is done once one of its times was done since the week began, or was due from then on, and none due by the week's end is still open.
- **Suggestions**, in the same answer, are worked out when read: open items whose last choice is for an earlier week, unless dismissed, the latest first, with how many weeks each was chosen for. Weeks skipped change nothing.
- **Writes:** `POST /api/weeks/{week}/objectives` chooses items, one or several suggestions kept at once, all or none (409 `closed` when one is done or dropped); `POST …/objectives/new` adds an item chosen at once, as one change set; `DELETE …/objectives/{item_id}` takes one out; `POST /api/weeks/{week}/suggestions` settles the suggestions at once, the `kept` ones chosen and the `left` ones not suggested any more, as one change set, so one undo (one left that was finished or chosen meanwhile is passed over); `POST …/suggestions/{item_id}/dismiss` stops suggesting it until it is chosen again, and is refused (404) once it was chosen for that week or a later one.
- **Quick add:** `GET /api/weeks/{week}/objectives/found?q=` finds up to ten open items with every word typed in their title or their parent's, those of their own title first, each saying whether it is `chosen` already. Its query is left out of the request log (`@unlogged`).
- **In a chat,** `objectives_choose` (`jess/tools/coaching.py`) chooses open items for a week, as you say, by any day of it. Only a chat has it.
- **Tests:** `tests/test_objectives.py`.

## The Objectives tab

`web/src/routes/week/objectives/`, from `plan-week-1-objectives.js` (features §7): the Week's second tab, `/week?tab=objectives`, of the week shown. The address also holds the day and the objective open (`&day=&open=`); changing tabs keeps the day. The tab counts what is done, once the week has begun.

- **The list:** not planned yet, to do, done, or one list for a coming week. Each with when it is planned (its next block, else the last that passed), its due date and its length; with tasks under it, how many are done and their length done of the whole. An amber dot marks a due date within 6 days, or passed, with nothing planned. On a computer the list is beside the one open; on a phone, its detail takes its place. `j` and `k` move, `d` finishes, Enter opens the page, `t` goes to this week. What you tick stays in its place while the list shows.
- **One objective:** when it is planned, due, its length, what it is part of, its tasks, Add for a task under it, Done, Open page, and Not this week, which leaves the item as it is.
- **Adding:** a combobox: the open tasks and projects that match, one chosen already marked, then a new task, in the space shown. Enter takes the one marked with the arrows, or adds a new one.
- **A new week:** this week's suggestions come first, all ticked, each with the week it would be ("2nd week"). Keep the ticked ones chooses them and stops suggesting the others. A coming week shows none, as this week's may still be done. A past week is only read: nothing is added or taken out.
- **Do it this week**, in the More menu of an open task or project, or Not this week when it is chosen (`this-week.ts`).
- **Offline** or when Jess doesn't answer, it says the objectives can't be read; what was read before stays, with its time.
- **What didn't fit** says why and offers its ways out on the objective's pane, as in [the calendar](frontend.md).
- **At the [weekly review](weekly-review.md),** last week's are looked back on and the next ones settled.
- **Tests:** `objectives.test.tsx`, `words.test.ts`.
