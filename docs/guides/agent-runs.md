# Runs of agents and their tools

A model's or an agent's run (tech §1.5, §1.8) works under a lease, which Stop cuts (`jess/commands/runs/leases.py`,
`stopping.py`). [As built](../as-built/runs.md) has what each part does.

```python
@agent_job(name="quotes.compare")  # its job: many short transactions, under the worker's cap on agent runs
async def compare(held: HeldRun) -> Outcome | Parked:
    task = AgentTask(Role.RESEARCH, prompt("compare", "Jess"), "Compare the quotes", Compared, to_outcome)
    return await in_background(held, task)


new = NewRun(RunKind.AGENT, "background", grants=grants_for(RunKind.AGENT, "background"))
await queue_run(session, compare, new)
```

- **Everything a run does goes through its `HeldRun`:** `held.work(commands).transaction()` for the database,
  `held.client` for `secrets`. Both carry its fence token, and raise `RunStoppedError` once it isn't current: let it
  through, never catch it to go on. `held.record` is only for what Jess notes about the run, such as its events and its
  cost.
- **Never hold a transaction while a model answers.** Stop waits for a commit under way, and for nothing else.
- **The loop is `AgentLoop`** (`jess/agents/loop.py`), for a chat's turn and, through `in_background`, for a job. Never
  call Pydantic AI's agents beside it, except `structured` (`jess/agents/structured.py`) for one typed answer without
  tools. A new prompt is a file in `jess/agents/prompts/`, in the words of the [voice guide](../brand/voice.md).
- **A question ends a job's run:** `in_background` returns `Parked` when a tool asked you something, and your answer
  starts the same job again from there, so return it as it is.
  - `attempt` (`jess/agents/background.py`) is the same without the end written for you: a job that ends its run itself,
    with what it writes, returns None.
  - It returns `Parked` too when every model rests, with `until`: a job that ends its run itself ends it with `park`
    (`jess/commands/runs/parking.py`), which plans the run that goes on. A task with `parks=False` gets the
    `ModelsRestError` instead, for what tries again in its own way.
  - When a spending limit stops one, `held.state` has where it was, or None when no model had answered yet: end the run
    with it and the job's name as `job`, and `go_on_from` starts the next from there.
  - A `Telling` (`jess/agents/telling.py`) as the task's `watcher` keeps what the run says it is at.
  - A task's `problem` says what is wrong with an answer that fits the type, in words for the model, which is asked once
    more.
  - A task's `waits` ends the run on approvals it raised, and `go_on_from` (`jess/commands/runs/parking.py`) starts the
    next, `told` what came of them.
  - What a run does before it asks isn't done again ([as built](../as-built/chat.md#questions)).
- **One change set for a turn:** each command a run executes adds to it, and its sub-runs' too. A command whose `apart`
  is true, which asks you something, has its own.
- **A run that needs another's answer** calls `in_sub_run(held, SubTask(...))` (`jess/agents/sub_runs.py`) and gets its
  typed result, or `SubRunFailedError`. Give it only what it needs to know. Its grants are a purpose of `grants_for`,
  with a row in the table of runs, and what no sub-run may do is refused whatever they say.
- **One typed answer apart from what the run read** goes in a run of its own, `run_apart(held)`
  (`jess/commands/runs/apart.py`), of kind `model` and without tools. Clean, tell it nothing of someone else's words:
  what it writes may then be used. With `tainted=True`, it is for the reader. End it with `finish`.
- **A new tool** is a function under `jess/tools/` with
  `@tool(name, description, arguments, answers=..., given_to=..., commands=...)`, or `command_tool(...)` when it is one
  command whose every field a model may set.
  - Name every command it runs: the command layer refuses the others.
  - `given_to` is every kind of run unless you narrow it, but for the
    [try of a routine's part](../as-built/routines.md#trying-a-part): one that only reads, and keeps nothing of its own,
    is added by name to `_IN_A_TRY` in `jess/tools/grants.py`.
  - One that needs its run's chat, for its items, files or your words, reads `held.about_chat_id`: `held.chat_id` is a
    turn's alone, and [work a chat handed over](../as-built/chat.md#work-in-the-background) has none.
  - `waits=True` is for one that raises a card and answers with its `decision_id`: the loop ends there, and the model
    gets your answer as its result.
  - `unrecorded=True` is for one given someone's content that is kept elsewhere: `tool_calls` then has the call without
    its arguments.
- **A tool that raises a card** gives the card's id as its `Result`'s `decision_id` too. It is kept with the call
  (`tool_calls.decision_id`), and is how a chat finds the approvals it asked for.
- **A tool that opens a screen of the app** gives its address as its `Result`'s `opens`, which code writes and never the
  model. The app follows only the addresses `ours` allows (`web/src/routes/chats/use-go-there.ts`;
  [as built](../as-built/views.md#by-asking)).
- **What a run may do by itself** is `RUN_COMMANDS` (`jess/tools/registry.py`). A command that changes your settings,
  your scheduling rules, your routines or the spending cap never goes there (D93): propose it as an approval
  (`jess/commands/proposals/`). Your own events change by an [effect](#effects) only. The brain's commands check the run
  themselves (`jess/commands/brain/in_runs.py`): keep a fact with `keep_fact`, never by choosing its confidence.
- **What a run does outside Jess** is an [effect](#effects), never a call of a provider from a tool.
- **An effect made elsewhere than through `secrets`**, as [on a website](../as-built/website-actions.md), calls
  `doing.client.may_have_acted()` before the first thing that may make it: cut short after that, it is uncertain.
- **The tools of connected servers** aren't registered: a run's are read from the database at each step
  ([as built](../as-built/services.md#in-a-run)), under the grants `services.read` and `services.act`, or
  `services.search` for a researcher. A script calls them through `services_use`, a registered tool that is
  `only_in_scripts`: no model is offered it.
- **What a tool answers** is a Pydantic model.
  - The items, events, pages, files the user added, files in Drive (`FileRef`) and threads of emails (`ThreadRef`) in it
    are found by their types and recorded in `run_sources` (`jess/tools/loaded.py`):
    - an answer that names items in a field of a new name adds it to `_ITEM_FIELDS`,
    - one that shows more of an item than its title without being an `ItemFields` joins `_whole`,
    - one that holds a page's text extends `LoadedPage` (`jess/commands/brain/loaded.py`),
    - one that quotes a file uses `SourceFile` and `SourcePassage` (`jess/commands/sources/views.py`),
    - [whose words it holds](#words-from-outside) is declared.
  - A refusal that says an item's title or notes is a `QuotesItemError`, given every item it quotes, so they are
    recorded too.
- **A tool that runs a program** calls `run_job(call, Job(command, hosts, key_id))` (`jess/tools/sandboxed.py`), and
  answers with its `Ran`: the task's files go with it and come back, and the taint is decided there
  ([as built](../as-built/workspaces.md)).
  - Never call `Sandbox` from a tool, nor put a value a model gave in the command's code: give it as an argument.
  - Files a tool writes go through `keep_files`. Its `commands` are `ASKS_FOR_ROOM`. One that only reads them calls
    `opened(call, to_read=True)`, which makes no folder and asks nothing.
  - What Show work must keep of its output is `Result.output`, and `code_of` (`jess/tools/code.py`) says what it ran.
- **What goes with a program but isn't the task's,** such as the script library, is `Job.beside`, under `.library/`: it
  never comes back into the task's files. `run_beside(call, job)` gives what the program left there. With `Job.whole`,
  the task's files change only when the program ended well.
- **A tool is a script's too,** unless `_NEVER` of `jess/tools/in_scripts.py` names it: one that runs a program, works
  on the task's files or goes to the web joins it. Its function in [`library/jess.py`](scripts.md#jesss-tools) is
  generated from its types. A tool with a new prefix says in `_READS` there what it reads, for the card. One that waits
  for the user (`waits=True`) ends the script too, which starts again with the answer.
- **A program reaches** only the hosts its job names, each one the user allowed, and only in a run that is given
  `web_download`; a script without tools reaches those it declares ([as built](../as-built/scripts.md#services)). A key
  goes by its placeholder, one for each run of a program.
- **The table of runs** (`tests/run_rows.py`, and `tests/model_run_rows.py` for a model's, checked by
  `tests/test_run_table.py`; [as built](../as-built/runs.md#the-table-of-runs)) says what each kind of run gets. A new
  trigger, agent job, tool, or command of a tool fails there until you write its row by hand.
- **A table that only you may change** joins `YOURS` in `tests/test_run_grants.py`, which tries every command there is
  as a run and compares those tables before and after.

## Parts of routines

A [routine of the user's](../as-built/routines.md) is made of parts. A part built in is a query, never a prompt: the
model only words what it gave, and the rows are shown without it.

```python
class Mails(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    days: int = 1


async def to_answer(session: AsyncSession, settings: Mails, now: datetime) -> list[PartRow]:
    return [PartRow(text=each.subject, untrusted=True, at=each.sent_at) for each in ...]


register_part(PartKind("mail.to_answer", "Mail to answer", Mails, to_answer))  # its name is stored
```

- **Register it at import,** from a module `jess.commands` imports. It gets the run's session and its moment, reads, and
  never writes nor calls a model.
- **One that starts work of its own** gives `of_run` in the place of `rows` (`no_rows`): it gets a `Moment`, with when
  the routine last ran and what started this run, and says in its rows what it started.
- **Your own parts, skills and scripts** take a run each, one after the other: `found_before`
  (`jess/commands/routines/found.py`) is what those before gave. Whatever a model is told of it goes through the gate,
  and a run told someone else's words starts tainted.
- **A new kind of event** is a class of `StartsOn` (`schedule.py`), its rows in `events.py`, each with a key that stays
  the same however often it is found, and its words in `saying.py`. Its name is stored, and `ck_made_routines_event`
  lists it.
- **Give no row when there is nothing to say.** Let an error through: the run shows that part as failed, and the others
  go on.
- **`untrusted` is true** for a row with any word someone else may have written, such as a subject or an event's title.
  It has no default.
- **`only_new=True`** leaves out a row that opens what an earlier part of the same run showed. `counted` gives the
  words, for one and for more, that count its rows with a `link` in the notification of
  [a routine Jess ships](../as-built/brief-and-wrap.md#what-they-say); `apart=True` counts them in a sentence of their
  own.
- **In a chat of another agent,** no tool is there unless `_IN_AN_AGENTS_CHAT` in `jess/tools/grants.py` names it. Add
  one only when all it reads is in a space, by a table with the policy `agent_spaces`: a new table that says which space
  it is in gets that policy in its migration.
- **A tool for a part of the user's own** is given to `GivenTo.ROUTINE_PART`: `CHATS` for one a chat has too,
  `CHAT_ONLY` for one that changes what runs by itself, or that settles what only the user can, as the weekly review's.
- **A routine Jess ships** is one of `SHIPS` in `jess/commands/routines/shipped.py`
  ([as built](../as-built/routines.md#those-jess-ships)); `runs_by` gives its run a script of its own. Its name, in
  `Shipped`, is stored too, and `ck_made_routines_shipped` lists it.
- **A write on a page** goes through `write_page`, which refuses a run anything outside the parts marked for Jess.

## Writing in the user's name

Every text a run writes in the user's name goes through one function
([as built](../as-built/writing.md#what-a-draft-is-given)):

```python
style = await how_to_write(held, Recipient(Channel.EMAIL, account_id, "ada@example.com"), answers=True)
```

- `style.instructions` goes in the prompt's instructions, and `style.examples` beside the text to answer. Never give a
  draft an email of the user's to anyone else.
- Keep `style.part_id` with the draft. When the user changes the draft, call
  `learn_from_edit(held, Edit(draft_id, part_id, wrote, yours))`.
- No run writes the page itself: a tool can only raise a card.

## Words from outside

Whatever someone else may have written is checked for orders to Jess and marked before a model reads it
([as built](../as-built/outside-words.md)). Code does it, from what each source declares; what declares nothing is taken
as someone else's, and a test fails.

- **A tool** names the type of its answer, `answers=`. Each type in it that holds text is declared with
  `declare(Type, Whose.X, *codes)` where the tool defines it, or in `DECLARED` (`jess/outside/sources.py`) for a view of
  a command. `codes` are its texts that are no words, such as a state or an id.
  - `WEB`: a page of the web, by its `address`. Held back without a card when it seems to give orders.
  - `YOURS`: written by you or by code.
  - `ITEM`: the item's it names in `id` or `item_id`.
  - `LABEL`: a label's own name, outside once a tainted run wrote it.
  - `ROW`: its own field `untrusted` says so. A new source stores that mark when it saves what it read.
  - `PART`: those of what it is part of.
  - `OUTSIDE`: always someone else's, or nobody can tell. When in doubt, this one.
- **Words that reach a model another way**, as in a prompt that code writes, go through `Gate(held)`
  (`jess/outside/gate.py`): `titles` for items' titles and labels' names, `answer` for a typed view, and `tell_items`
  (`jess/agents/about_items.py`) for whole items, which records them too.
  - A page of the brain is a `PageRead` (`pages_now`, `jess/commands/brain/loaded.py`) given to `answer`; `tell_page`
    (`jess/outside/pages.py`) is for a call that must name each fact.
  - Record the items and pages with `record_sources` first, which taints the run when their words are someone else's.
  - No transaction is open meanwhile: the gate may call the classifier.
- **A new kind of material**, such as a mail or a page, is read by `read_outside` (`jess/outside/reader.py`) in a run of
  kind `model`, tainted and with no grant.
  - Several short ones go in one call with `read_several`, which gives the verdict on each. One long text whose
    sentences the answer points at goes with `read_numbered`: code numbers them, and checks each place the model gives.
    It gives a typed report.
  - Act on its typed fields only; its free text is still someone else's, so keep it marked with its source.
  - `HeldBackError` and `UncheckedError` mean nothing was read: leave the material waiting.
  - A new place gets its name in `FoundIn` (`jess/commands/decisions/beside.py`), for the card.
- **Test** that the words reach a model only inside markers, with `unmarked_in` (`tests/outside_desk.py`).

## Effects

An effect is anything a run does outside Jess's own database: an event of yours moved, a mail sent.
`jess/commands/effects/` decides whether Jess makes it, asks you or refuses, and makes it once
([as built](../as-built/effects.md); tech §1.5, D119, D120). Adding one takes its class and a tool; the card, the rules,
the tick, the journal and Settings' list come with it.

```python
@register_effect  # at import, in a module `jess.commands` imports: Settings then lists it
class MoveEvent(Effect):
    action = "calendar.move"  # stored: never rename it
    provider = Provider.GOOGLE  # whose connections have it; None: none is needed
    limit = Limit.NONE  # MONEY and EACH_TIME always ask, DELETES is told at least
    does = "move events"  # "Don't ask again to move events in Work"
    does_for = None  # "email": the tick is then for the recipients, "Don't ask again to email Marta (marta@…)"
    happened, did_not = "It moved", "It didn't"  # what you answer when Jess can't tell
    yes_label, no_label = "Move it", "Leave it"
    ...  # its arguments, as fields

    async def read_target(self, doing): ...  # its version now, and what a card says of it; None: it makes something new
    def declare(self, target): ...  # Declared: connection, space, target, recipients, text, reaches others, undoable
    def for_target(self, target): ...  # optional: the class for it as it is now, as for an event with or without guests
    def title(self): ...
    def unsure(self): ...  # optional: the title of the card when Jess can't tell, "I can't tell if … moved"
    async def page(self, session): ...  # optional: where you check it yourself, linked beside that card
    def facts(self, target): ...  # the card's lines: the real values, every recipient included
    def for_checker(self, target): ...  # the same for the safety checker, without a word of a run or of someone else
    async def perform(self, doing): ...


@tool("event_move", "…", Move, given_to=NOT_SUB_RUNS, commands=(RequestEffect,))
async def move(call: Call, given: Move) -> Result:
    return await run_effect(call, MoveEvent(...))  # built by code, from ids and typed values
```

- **`declare` reads the real action**, never a model's word for it: every guest is a recipient, and `reaches_others` is
  true also when nobody can be named, as for a public link. When in doubt, say it reaches others and can't be undone: it
  then asks.
- **`target` names the thing, not the wording:** a no is kept for this action on this target, so a reworded one must
  have the same. For something new, name what it is about, such as the thread or the recipient. When one target may be
  several questions, `matter` in `Declared` is what the card and the no are about instead, as for [time
  off](../as-built/effects.md#time-off) in each space.
- **Everything outside goes through `doing.client`:** it names the effect on each write, and `secrets` refuses one that
  neither your yes nor a rule allows. A yes lets one write out, so an effect is one write. One that is many uses of a
  server's tool gives them all as `uses` in `Declared`, 500 at most, and makes each with `doing.client.for_use(use)`:
  each goes out once, and one that was refused isn't sent again.
- **`perform` runs once and is never tried again.** Raise `EffectFailedError` when the service said no; any other error,
  once a write may have arrived, makes it `uncertain` and asks you. Name `doing.version` in the write when the service
  can refuse another version, and `doing.key` when it takes an idempotency key.
- **Undo of what was made** is the effect's own: what it writes in Jess goes through a command of its own. The journal's
  commands are `final`: they have no undo.
- **`text` in `Declared`** is every free text a run wrote that someone else gets: without it, neither the
  confidentiality checks nor the comparison with the [core facts](../as-built/effects.md#the-core-facts) looks at the
  effect. `changes` names the event it is about.
- **`recipients` are checked** ([is it really them](../as-built/effects.md#is-it-really-them)): give each its `name`,
  whoever wrote it, as it only says whom to compare with. A reply gives `answering`, from the headers of the message it
  answers. An effect that can go to another address of the person has `readdressed`, with `sends` ("Send") for its
  buttons, and `goes_to` ("This email goes to") for the comparison.
- **`asks` in `Declared`** always shows a card, whatever the rules say, with no "Don't ask again". Its text is the
  card's no, such as "Wait a week".
- **When the service can tell** whether the effect was made, set `can_look` and write `was_made`: it is asked after a
  call without an answer. Say True only for this very effect, never for one that looks like it.
- **What goes in a thread of emails** gives `thread` in `Declared`, the names of its `files`, and `send`, which
  `secrets` compares with the email. `told` has the whole message for its card, whose frame quotes its text, and
  `declined` does what a no leaves to do ([as built](../as-built/mail-replies.md)).
- **`for_checker` keeps outside words out:** ids, times, amounts and names you wrote yourself. Say that a text is there,
  never what it says. A message Jess writes for the user gives `add_message` the user's own words in it.
- **A check** on what goes out is a function given to `register_check` (`deciding.py`). It returns the warning its card
  shows, or None. It can't allow anything. It runs inside the command's transaction, so it never calls a model or a
  service: one that needs an answer from outside is built as `core_sharing.py` and `recipients/` are, and joins
  `checking.py`. The command gives back what to ask, `doing.py` asks, and the next request carries the answer. No answer
  is a warning.
- **No effect that spends** before the passkey for it is built (M19): a tap is all a card takes now.
- **Tests:** `tests/effect_desk.py` has an effect with the real `secrets` service, and shows how to stand in for the
  service it changes. `jess/commands/own_events/` is a real one to follow.
