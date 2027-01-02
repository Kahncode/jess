# Views, as built

One filter for every view, the views you keep, and views made by asking
([features §19b](../spec/features/09-views-and-channels.md)).

## The filter

The same fields everywhere, each optional; what is set narrows together.

| In the app and its address | In the API | Finds |
| --- | --- | --- |
| `space` | `space_id` | the items of a space |
| `project` | `project_id` | what is under a project, at any depth |
| `label` | `label_id` | what has a label; life areas are labels |
| `who` | `owner` | what is for you, for Jess or for both of you together |
| `status` | `status` | one status; without it, [what is open](#without-a-status) |
| `window` | `window_id` | what has a planned time to come that starts in this window |
| `goal` | `goal_id` | all that is under a goal or serves it |
| `due` | `due` | `this_month`: due by its end, what is late included |
| `planned` | `planned` | `today`, or `no_time`: yours or shared, open, neither waiting nor set aside, and with no planned time to come |

- **On the server** it is `ViewFilter` in `jess/commands/items/filters.py`; `conditions()` turns it into the query's.
  `GET /api/items`, `GET /api/plan/timeline`, `items_search` and `views_show` use it, and so can any endpoint of a new
  view.
- **In the app** it is `Filter` in `web/src/routes/views/filter.ts`; `finder()` is what both the list and the week ask,
  so one filter finds the same items in both.
- **The views that come with the app** (All, Today, Waiting on someone, Jess is doing, No time yet, Due this month) are
  filters too: `presets()`.
- An item's planned times to come, and the windows they start in, come with the lists
  (`jess/commands/items/planned.py`).

### Without a status

The app's list and week, and the count `views_show` gives, keep to what is open. `GET /api/items` and `items_search`
give every status but dropped, so a caller that wants the open ones alone names each open status.
`items_search` takes no goal, window, `due` or `planned`.

## The address

`/projects?label=…&status=…` or `/week?…`: the same address opens the same view on another device.

- The space chosen on a device counts when the address names none, so the app writes the space beside any other filter;
  `space=all` is every space, and stays when the last filter is taken off where the device has a space chosen.
- A kept view's space is its own: the app's views open, and are counted, in the device's, which deleting a kept view
  leaves as it is.
- `view=<id>` is a view you keep. Alone, it follows what is kept. With filters beside it, those are changes not saved.
- `called=` and `asked=` are the name and your words of a view made by asking that isn't kept yet.

## In the week

What the filter doesn't find is faded and says "not in this view", never hidden: it takes its time all the same, and
each day's time left is the same with or without a filter (`web/src/routes/week/matching.ts`).

- A trip to or from an appointment, and a block's old place, go with what they are for. A trip of yours goes with its
  project, and is clear when the filter is that project.
- An event of Google is no task: it stays clear only when a space alone is set and its account is of that space.
  Time off of a day or more is the same, by the spaces it is for.

## On the timeline

[The timeline](web-plan.md#the-timeline) has the same filters in its address, and the API applies them. Without a status
it also shows what was done in the last week. List and Timeline keep the view and its filters; a view is kept and
changed in the list or the week only.

## The views you keep

Table `kept_views` (`jess/db/kept_view_models.py`), written by the commands of `jess/commands/kept_views.py`, each with
Undo: a name of its own, whether it opens the list or the week, its filter, and its place among the others.

- Routes: `GET` and `POST /api/views`, `PATCH` and `DELETE /api/views/{id}`, `POST /api/views/{id}/move`. A name you
  already use answers `409` `view_name_taken`.
- They are under Yours beside the list, and in Views on a phone. Keep as a view, Save in the view, Rename, Move up, Move
  down and Delete are beside the filters (`web/src/routes/views/bar.tsx`). A change shows on every device at once.
- **What is gone:** the filter holds plain ids, with no foreign key, so a view whose project, goal, label or window is
  gone, a dropped project or goal included, finds nothing open, says which one is gone, and can be changed. A label
  merged into another takes its views with it.

## By asking

`views_show` (`jess/tools/views.py`), in chats alone, takes names in your words: "Show me what waits for someone in
Home".

- Code looks each name up among what exists. One that is nobody's, or that two things share, opens nothing: the model
  gets the close ones, and what else has that name, and asks you.
- It answers with the address, which code writes; `tool_calls.opens` keeps it. If you follow the reply, the app goes
  there when it ends; a link stays under the reply. The app follows only its own list and week
  (`web/src/routes/chats/use-go-there.ts`).
- It is kept only once you say so (`keep`), or with Keep as a view.

Tests: `tests/test_kept_views.py`, `tests/test_item_lists.py`, `web/src/routes/views/views.test.tsx`,
`web/src/routes/projects/data.test.ts`, `web/src/routes/chats/opened.test.tsx`, `tests/test_timeline.py`,
`web/src/routes/projects/timeline/timeline.test.tsx`.
