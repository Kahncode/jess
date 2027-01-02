# How to work with me

What you write for Jess to read (features §6, §16b; tech §2.6, §4.5; D106, D112; migrations 0043 and 0053), and the
strict line of it that can become a scheduling rule. Part of the [backend](backend.md); its page is in the
[front end](web-settings.md#how-to-work-with-me). `jess/commands/agreement/`.

- **The pages** (`working.py`, tables `agreement_docs` and `agreement_revisions`): `GET`/`PUT /api/agreement/working`.
  One page for you and optionally one per space, each with two texts, working together and how to judge your tasks.
  Yours starts with a default text (`texts.py`), which is only written once you save. A space's with both texts empty
  counts for nothing, and removing a space removes its page.
- **The soul file** (`soul.py`): `GET`/`PUT /api/agreement/soul`, how you want Jess to talk, empty until you write one.
- **Saving either** (`docs.py`): at most 4,000 characters for the two texts of a page together, 2,000 for the soul file;
  a longer save answers `422 too_long`, with its `length` and the `cap`. A save names the revision it started from, and
  is refused with both versions (`409 body_changed`) when it isn't the current one, as an item's notes are.
- **Who reads them** (`how_to_work`): every run, in the stable part of its prompt, yours then that of the space it works
  for: a [chat](chat.md#chats-and-turns) (the space of its first item, when its stable part is made), an agent in the
  background, [sorting](captures.md#sorting) and [splitting](captures.md#splitting-a-big-task). A run that asks you
  something keeps its stable part with its state, so it goes on with the same one. The soul file is read by chats alone.
  Two calls leave them out: the one that compacts a chat, and the one below, which reads only the lines that changed.
- **A strict line** (D106): a save queues `agreement.look`. When a line is new since the revision the save started from,
  and was never offered, a run (`strict_run.py`, the role Sorting) reads those lines alone and says which are strict,
  and which built-in rule each would be. Each gets one card (`agreement.rule`, `strict.py`), which shows that rule in
  the words of Schedule rules. A line no rule says in full gets none, nor does one whose rule is there already, and
  neither does one on a kind of work in a space's page: a rule applies to a space or a kind of work, never both.
- **Your answer** makes the rule (`agreement.make_rule`), asked before it is broken or followed when possible, or makes
  none. Where [only one of its kind](scheduling.md) may exist for what it applies to, the card says which one it takes
  the place of. From then on it is a rule like any other: removing the line leaves it.
- **Once per line:** the line, without its case, spaces and final stop, is the card's matter, so it is offered again
  only once it reads differently. A save that takes a line away closes its card if it is still open. With no model
  picked, nothing is read; when the model can't be reached, it is tried again with the backoff of runs.
- **Never a run:** no run may save a page or make the rule (`tests/test_run_grants.py`). Tests: `tests/test_working.py`,
  `tests/test_soul.py`, and the stable part in `tests/test_chats.py` and `tests/test_background_agents.py`.
