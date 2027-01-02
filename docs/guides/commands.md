# Commands and decision cards

How to write user data, and how to ask the user. What is built: [as built](../as-built/commands.md).

## Commands

Every write of user data is a command (§2.1, `jess/commands/`). A write to a recorded table outside one fails: the
trigger refuses it (SQLSTATE `JS001`).

```python
class RenameSpace(Command[SpaceView]):
    command = "spaces.rename"  # unique and stable: change sets store it
    space_id: UUID
    name: SpaceName

    async def apply(self, session: AsyncSession) -> Done[SpaceView]:
        ...  # read and write with SQLAlchemy, in the caller's transaction
        return Done(f'Renamed the space "{old}" to "{self.name}"', view, space_id=view.id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        created = await execute(session, CreateSpace(name="Before"), actor=Actor.YOU)
        return cls(space_id=created.value.id, name="After")


done = await execute(session, RenameSpace(space_id=space_id, name="Office"), actor=Actor.YOU)
done.change_set_id, done.value  # the change set, None if nothing changed; what apply returned
```

- **Typed:** a command is a frozen Pydantic model; a route may take it as its body. Its module is imported by
  `jess/commands/__init__.py`, which registers it.
- **Recorded:** `execute` runs `apply` in a savepoint of the caller's transaction, under a change set. The trigger
  records each row's values before and after; several writes to one row make one change. Then the change set is written:
  the actor (`you`, `jess`, `system`, `agent`), the summary in plain words, the space (a plain tag), the command's name.
  A command that changes nothing records nothing.
- **Refused:** raise a `CommandError` (409) or `NotFoundError` (404) subclass with a `code`: the savepoint rolls back,
  and the API answers `{"error": code, "detail": ...}`.
- **Rules across rows:** a rule the database keeps over several rows, such as an item never inside itself, is a
  constraint trigger or key `DEFERRABLE INITIALLY DEFERRED`, so a command may pass through a broken state.
  - `execute` and `undo` check them before the command ends (`check_rules`): a broken one refuses it as
    `RuleBrokenError` (409 `rule_broken`, with the `rule`), in its savepoint, and never fails the commit.
  - A trigger names its rule in the `HINT` of an error with a `JS0nn` SQLSTATE; a key, in `RULE_KEYS` of
    `jess/commands/refused.py`.
  - A command checks the rule first itself, for a clearer refusal; the database's check also covers undo.
  - A command that changes the items' parents or `blocks` links takes the user's tree lock (`lock_tree` of
    `jess/commands/items/common.py`, `jess_lock_item_tree()` in SQL) before it locks any row, so two transactions can't
    build a loop together; undo takes it too, first, for a change set that touched `items` or `item_links`.
  - The database's loop checks take it too, but only when the tree changes (an item's parent changed, a `blocks` link
    written): taken on every write of an item, after the command's row locks, it would wait in the reverse order and
    deadlock.
- **Who acts:** while a command runs, the transaction setting `jess.actor` holds its actor, beside `jess.change_set_id`,
  for triggers that write history, such as an item's status change in `item_events`.
  - A command that is your word, such as confirming an address someone claims, sets `only_yours = True`: `execute`
    refuses it to any other actor (409 `only_yours`).
- **Your other agents:** in the transaction of a [key](../as-built/agent-keys.md), `execute` takes only commands that
  set `agents_right` (`AgentsRight.ADD` or `UPDATE`, `jess/commands/actors.py`) to a right the key has, with
  `actor=Actor.AGENT`; all others are refused (403 `not_for_agents`), and so is undo.
  - A new command is closed to them until it sets it.
  - `Actor.AGENT` is refused anywhere else.
- **What follows your rows,** kept beside them for the engine, such as a routine's next wake:
  `follow_tables(tables, follower)` (`jess/commands/followers.py`) runs it at the end of each change set that wrote in
  one, an undo's too, as part of it. For a routine whose times follow a setting, the follower calls `keep_next_time`
  (`jess/commands/runs/next_time.py`), which leaves alone a wake that was moved or skipped, is due or runs.
- **Undo:** never write one.
  - `undo(session, change_set_id, actor=...)` puts every old value back as a new change set, only while every value the
    change set wrote is still current (D53), and raises `ChangedSinceError`, naming what changed, otherwise. It locks
    the change set and the rows it compares, so two undos apply once and no write slips in between.
  - Rows that go for good, the passages of files (`_GOES_FOR_GOOD` in `jess/commands/changes.py`), aren't compared:
    those still there are put back, and one deleted since never refuses the undo.
  - A change set that wrote in a calendar is undone with `undo_change_set` of `jess/commands/calendars/undoing.py`,
    which takes any change set; `undo` refuses it (`wrote_events`).
- **Files with the rows:** a command that also writes files reads and writes them in `apply`, its row first.
  - It raises `ReadAgainError` when a file changed since it read it: `execute` then starts it over, and after three
    tries refuses it (409 `changed_meanwhile`).
  - `prepare(session)` runs before each try, outside the command's change set, for what must be recorded on its own
    first; its `ChangeSetRow` has `of_run=False`, so in a run it stays apart from the run's own changes.
  - `on_failure(session, take_back)` (`jess/db/database.py`) puts the files back should the transaction fail; write them
    with `in_thread_to_its_end(work)`, which a cancellation waits for, never `asyncio.to_thread`, and register
    `take_back` inside `work`, once they changed; `data_root(session)` is the data folder. What was written in an
    account is taken back the same way: `take_back` may return a coroutine, which never uses the session.
  - A command that needs an account reaches `secrets` with `through(session)` (`jess/db/database.py`): the run's own
    client in a run. Only a project's files in Drive do so, since each save has to compare what is there.
  - The [brain](../as-built/brain.md)'s commands work so.
- **Tested once:** `example` sets up what the command needs, through other commands, and returns one to run.
  `tests/test_commands.py` runs every registered command, undoes it and compares the database with the start, so a new
  command needs no test of its own for that.
- **Failures** that Activity shows, such as a calendar that can't be read, are recorded with `record_failure`: a change
  set with no changes, never undoable.
- **Final:** a command that records something done outside Jess sets `final = True`: Activity shows it, and undo refuses
  it (409 `not_undoable`), as putting the rows back would take nothing back. One that wrote no recorded row, such as the
  deletion of a file, returns its `Done` with `entry=True` to be in Activity.
- **History** that is never undone, such as a note in an item's update log (append-only, not recorded), is written
  beside a change set with no changes from `record_entry`, so Activity shows it.
- **Undo refused by the database:** when the old values break a key, because something written since depends on them or
  took their place, undo answers 409 `conflicts` and changes nothing.

## Decision cards

Anything that needs the user asks with a card (`jess/commands/decisions/`, features §9b). Register its kind once, at
import, with its template and the command each answer runs:

```python
class ItemPriority(DecisionKind):
    name = "items.priority"  # stored with each card: never rename it
    template = Template.CHOOSE

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        return ChangeItem(item_id=card.item_id, priority=answer.option)  # runs in the answer's change set


register_kind(ItemPriority())
await execute(
    session, RaiseDecision(kind="items.priority", matter_key=f"priority:{item_id}", payload=...), actor=Actor.JESS
)
```

- **One card per matter:** `matter_key` names the matter, `material` the state it is raised with. Raising it again with
  the same `material` changes nothing, even once the card was answered or dismissed. An approval raised with
  `again_after_yes` is asked again after a yes: only for a change that you made and then took back.
- **What it is about:** `about`, given to `RaiseDecision`, keeps typed data of the kind's own with the card, for its
  `beside` and its answer. An answer that writes in a calendar does it in the kind's `carry_out`, in the request, as one
  change set with the answer (`jess/commands/planning/answering.py`). It may also leave the card open, with `again=True`
  and new words, when what it offered is gone. When what a yes does waits while Undo can take it back, the kind's `held`
  gives the seconds, sent as the answer's `held_s`: the app counts them down.
- **Whose words:** `words` says whether a card may hold someone else's words, in it or beside it (`CardWords`): none
  (`OURS`), those of its items (`ITEMS`), or those of the run that asked (`RUN`). Left out, it may (`OUTSIDE`), and a
  [chat about it](../as-built/chat.md#about-an-inbox-card) is tainted. Declare less only when code writes every word.
- **Approvals and text:** an `ApprovalKind` writes the whole card from the action in `describe`, or in `describe_for`
  when the card also says why Jess asks, from what code gives as `about`; raise it with
  `approval(kind, action, matter_key=..., expires_at=...)`. A yes runs exactly that action; no text from a model reaches
  the card. Any card's payload holds plain text and Markdown without HTML; never markup, styles or component names
  (D48).
- **Standing:** a kind with `standing = True` stays until what it asks for is done, which its own code sees: no answer
  or dismissal closes it, and it is always under This week.
  - The recovery kit's is one (`jess/commands/secrets/recovery_kit.py`). With `by_time = True` too, it is listed by its
    time to decide by, as any other card: an account that stopped working is wanted now
    (`jess/commands/connections/incidents.py`).
  - A kind that can be answered, but has no time to decide by and belongs under This week, sets `this_week = True` alone
    (`jess/commands/backups/cleanup.py`).
- **Later:** a kind with `stays = True` isn't closed by a dismissal: it loses its time to decide by and waits under No
  rush.
  - The questions about [what you add](../as-built/captures.md#questions) are of this sort, and so is the one about a
    [task put off three times](../as-built/replanning.md#what-slipped).
- **A time to decide by, or why not:** a kind's cards have a `decide_by`, or the kind says in `undated` why they have
  none: without either, `RaiseDecision` is refused.
  - A time Jess chose by itself, and no deadline of the world set, is named in the kind's `own_times`: it
    [waits while the user is off](../as-built/time-off.md#what-waits-while-you-are-off).
  - It is what [may interrupt the user](../as-built/notifications.md): a card notifies on its own, and nothing else asks
    for a notification.
  - A failure of something the user depends on sets `notifies = NotificationKind.FAILURE`, with `depends_on` (the
    routine or connection "Less of this" is about) and, when one card can be about several incidents, `incident`.
  - A routine that is one of the user's check-ins declares `check_in`, its title, and `tells_output` when its
    notification says its run's output: words of code alone, never of what it read.
