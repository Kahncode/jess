# Tell me when

"Tell me when the ski pass goes on sale": Jess looks at a page of the web, or at what a tool of a connected app reads,
and tells you once (features §8, §17; tech §3.3, D199). The code is `jess/commands/watching/`, and the chat's tool
`jess/tools/watching.py`.

## Asking

`tell_me_when` is for a chat alone. It takes what you wait for, an address or a tool with its arguments, how often to
look (an hour by default, from 15 minutes to a week) and, if you gave one, a deadline.

- **An address** has to be one you wrote, or one opened for this chat, as for [a researcher](web-research.md). **A
  tool** has to be one that reads, in the chat's space.
- Jess reads it, writes the script, tries it, and sets the condition `watch.script` with a reminder on it: on your item,
  or on a new follow-up.
- The answer says what it sees today and how often it looks. If it has happened already, nothing is set and Jess says
  so. If the page says nothing about it, neither.

## The script

A script on `library.watching` (`jess/library/watching.py`) gets the text, and gives back four things: whether it
recognised it, the part that matters in the text's own words, whether it happened (or that only a reader can tell), and
a small value to keep.

- **Written** in a run of one model with no tool (`writing.py`), up to three tries. It has to pass the library's checks,
  recognise the text of today, and agree with what the model read there.
- **Used at once**, though it comes from someone else's words. `library.keep_watch` takes one pure script named
  `watch_…` and its tests from such a run, and refuses anything else.
- **Hidden from conversations:** it may hold words of the page, so it isn't in the index, `scripts_find` or
  `scripts_read`. You see it in the library.
- It stays in the library once its condition fired or was removed.

## A look

The condition's check starts a run, `conditions.look`, one at a time. None starts once the item is done or dropped, or
while Jess is paused on it.

1. Jess reads the page or the tool, by the same rules as everything else on the web.
2. The script says what it sees, in the sandbox, with the text alone.
3. When code can tell, that is all: no model. Otherwise the small model reads what changed, and only when it changed. At
   a spending limit nothing is kept, so the same change is read once there is room.

When it happened, the condition fires and the reminder's card has the page's words. It ends there, at its deadline, or
when you finish or drop the item or remove the reminder.

## What is never news

An error, a page with no text, a page that now leads to another address (a sign-in, most often), a tool that fails, a
text the script doesn't recognise, a script that fails, and a change that seems to give Jess orders or couldn't be
checked for them. Each leaves what it saw last as it was, and the reminder says that it can't be read right now.

- **The text is there and isn't recognised:** after three looks in a row, the script is written again from the page as
  it is now, once. If that works, Activity says so and it goes on. At a spending limit, or while the page, the check for
  orders or the sandbox fails, it isn't tried, and the next look does.
- **It can't be mended, or can't be read for a day** (and three looks): one card, `conditions.broken`, with Try again,
  which looks at once and ends a pause, and Stop looking, which removes the reminder and keeps the item. It goes by
  itself once a look works.

## The number of a goal

A [goal's measure](goals.md#read-by-a-script) is read the same way: its script gives a number (`Seen.number`) in place
of whether something happened.

## Tests

`tests/test_watching.py`, on an invented web and a fake MCP server, at a test's time (`tests/watch_desk.py`): the hourly
look without a model, told once; errors, sign-ins and empty pages; a change that only a model can read, at the spending
limit too; a change held back; a page made again, at the limit too; and the same on a connected app.
`tests/test_watching_keeps.py`: what a run that read outside words can't keep.
