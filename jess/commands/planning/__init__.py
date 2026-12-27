"""
The plan (features §7; tech §2.3, §3.6): replanning, moving a block, and the ways out of what didn't fit.

- `starting`: a run asked for, its job queued. `runs`: one at a time, each kept with its result, and the plan as read.
- `replanning`: the job, from the sync of the calendars to the write of the plan. `placing`: an exception's one task.
- `draft`: the first plan, shown before it is written, and whether it still holds when you say yes.
- `gathering`: everything a plan depends on, as the solver takes it, from `tasks`, `rules`, `lengths` and `blocks`.
- `writing`: the plan as changes, in one command. `feasibility`: the due dates at risk after the weeks planned.
- `reporting` and `result`: what a run tells you, or why it did nothing.
- `following`: what you changed in Google. `moving`: a block you move or unpin in Jess.
- `freeing`: what a finished or dropped task had planned. `ways_out`: a task moved to next week.

- `sources`: what a plan is made from, as the database has it. `fresh`: your calendars, synced first.

A run plans the week, and only you start one. Between two of them:

- `passed`: what slipped, kept once, and how often a task was put off. `slipping`, `slipped_words`: its new time, or what
  to ask. `end_of_day`: when that is looked at. `slipped_day`: what slipped on a day, and where it went.
- `in_the_way`: the question about a task put off three times.
- `arriving`: a new task, or an appointment on top of a block, queues the job of `keeping`, which places the one and
  moves the other, and gives what slipped a new time. Nothing else is ever placed or moved without your yes.
- `beside`: a place for one thing in a plan that stays as it is. `checking`: the daily check.
- `offers`, `offer_words`, `cards`: what a card offers, its words, and one card for each matter.
- `answering`, `taking`, `beside_card`: your yes, with its events, and what the Inbox shows beside the card.
"""

from jess.commands.planning import (
    answering,
    cards,
    checking,
    end_of_day,
    following,
    freeing,
    in_the_way,
    keeping,
    moving,
    replanning,
    starting,
    ways_out,
    writing,
)

__all__ = [
    "answering",
    "cards",
    "checking",
    "end_of_day",
    "following",
    "freeing",
    "in_the_way",
    "keeping",
    "moving",
    "replanning",
    "starting",
    "ways_out",
    "writing",
]
