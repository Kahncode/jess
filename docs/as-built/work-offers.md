# Work Jess offers

What is built of Jess seeing what it could do on your tasks, and learning what it may take (features §9, tech §2.6,
D195, D196): `jess/commands/work_offers/`, with the models in `jess/db/work_offer_models.py`; migration 0113. The work
itself is [Jess's work on tasks](own-tasks.md).

| Table | What |
| --- | --- |
| `work_kinds` | a kind of work, in one space: its name ("compare offers") and what belongs to it |
| `work_offers` | what Jess would do for a task, and what became of it: `waiting`, `open`, `accepted`, `refused`, `began`, `withdrawn` |
| `work_looks` | the state in which each task was looked at. The engine's own, so no undo touches it |

## Looking

- **What is looked at:** a task of yours that is open and kept, whoever added it, and what
  [going through a source](sources.md#going-through-it) found that nobody asked for but Jess could do.
- **Once for each state:** a state is the task's title, its notes and its space, by their hash. The worker's pass
  (`looking.py`) finds the new ones, waits until the words stayed the same for two minutes, and starts five looks at a
  time at most. A new date, length or status is no new state. What you never get to is
  [looked at again](slow-burn.md#what-jess-prepares) in the same words.
- **Never looked at:** a task you refused an offer on, one you left alone or that is in something you did, a step Jess
  left for you, one Jess is on, and one that [something holds](own-tasks.md#what-holds-it), until nothing does. Over a
  spending limit, or with no model picked, looks wait.
- **The look** (`look_run.py`, run `work.look_run`) is one typed answer of the cheap model, with no tools: nothing, or
  what Jess would do, what would still need your yes, and its kind, by the short name of one there is or as a new one.
  One that fails is tried again after one and two hours, then not until the task changes.

## What code makes of it

`OfferWork` (`offering.py`) reads the level of the kind from your trust rules alone:

| The kind | What happens |
| --- | --- |
| New, or with no rule, or "ask" | A card, `work.offer`. Three are open at most: the next wait for room |
| "Tell" | The work begins (`began`). Activity says so with the rule that let it, and so does the evening wrap (`wrap.began`), with Undo. Once you undo one, no work begins by itself on that task again, whatever its words become |
| [Quiet](#learning), after a no or a correction, and not allowed | Nothing. An offer that already waited goes on waiting |
| One Jess worked on for this task already | Nothing: no kind comes twice on a task |

- **The card** says what Jess would do and what it would still ask, with "Do it", "I'll do it myself", "Not this one",
  and the tick "Don't ask again to compare offers, in Home", which goes with "Do it". It has no time to decide by, so it
  never notifies, and it can be left for later.
- **A yes** starts the work (`items.work`, with the sources of the run that thought of it). The task stays yours.
  Undone, the work stops and the card is back.
- **A no**, either of the two, is final for that task: code never looks at it again, whatever its words become. For what
  a source led to, "I'll do it myself" makes it a task of yours, and "Not this one" leaves it out. When it is about a
  task there is, that task keeps your no.
- **A card closes by itself** when its task is done, dropped, [left alone](slow-burn.md#settings-and-answers) or given
  to Jess, or when the task's new words lead to something else. After an agent finished the task with its key, the
  worker's next pass closes it, and an answer meanwhile is refused.
- **An offer that waits** is asked, or begun, only for the words and the space that were looked at (`standing.py`): once
  either changed, the look at the new ones decides. What a source led to is looked at again when it goes in another
  space now.

## Learning

- **The count** (`kinds.py`): your yeses in a row, for a kind in its space. A no, or "not right" about the work that
  came of it, starts it again. After five, one card offers to stop asking (`work.allow`, `asking_less.py`), once ever.
- **Offered less:** after a no or a correction, the kind isn't offered for three days, and twice as long after each one
  more in a row, up to 96 days. A yes ends that.
- **The rule** is `work.<id of the kind>` under the connection `jess`, "tell" at most, and only in the space of its
  kind. It is listed with [the other rules](effects.md), changed and removed there. No effect has that name, so it lets
  nothing be sent, bought, booked, shared or deleted.
- **Only you allow a kind:** by the tick, by a yes to `work.allow`, or in Settings. `work.answer` and `trust.set_rule`
  are refused to every run.
- **Removing a space** removes its kinds and closes their cards. What you refused on a task stays refused, and work
  under way goes on where the task went.

## Someone else's words

- The words of a task from outside are checked and marked for the look, and held back ones lead to no offer.
- It asks, unless you allowed that kind yourself: nothing the words say changes a level.
- A new kind is named in Jess's own words: a name found in the text is asked again once, then the look fails. What
  belongs to it isn't kept, and no other look and no list in Settings has it before your yes to its card.

## On screen

[The Inbox](web-today.md#what-jess-learned-and-the-work-it-takes),
[What I can do alone](web-settings.md#what-i-can-do-alone) and [the task's page](web-plan.md#jess-on-it). What sits
beside each card is typed (`jess/commands/decisions/task_work.py`): the offer's task, what Jess would do and what would
still ask; for `work.allow`, your last yeses, five at most. The journey is `web/e2e/work.spec.ts`.

## Tests

`tests/test_work_offers.py` and `tests/test_work_offers_security.py`, on `tests/offers_desk.py`. How well models find
what to offer: the [model benchmark](../guides/model-benchmark.md)'s job `offers`.
