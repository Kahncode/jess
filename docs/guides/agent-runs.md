# Runs of agents and their tools

A model's or an agent's run (tech §1.5, §1.8) works under a lease, which Stop cuts (`jess/commands/runs/leases.py`, `stopping.py`). [As built](../as-built/runs.md) has what each part does.

```python
@agent_job(name="chat.turn")  # its job: many short transactions, under the worker's cap on agent runs
async def turn(held: HeldRun) -> Outcome:
    answered = await call_tool(held, "items_search", {"text": "invoice"})
    ...


new = NewRun(RunKind.AGENT, "chat", grants=grants_for(RunKind.AGENT, "chat"))
await queue_run(session, turn, new)
```

- **Everything a run does goes through its `HeldRun`:** `held.work(commands).transaction()` for the database, `held.client` for `secrets`. Both carry its fence token, and raise `RunStoppedError` once it isn't current: let it through, never catch it to go on. `held.record` is only for what Jess notes about the run, such as its events and its cost.
- **Never hold a transaction while a model answers.** Stop waits for a commit under way, and for nothing else.
- **One change set for a turn:** each command a run executes adds to it, and its sub-runs' too. A command whose `apart` is true, which asks you something, has its own.
- **A new tool** is a function under `jess/tools/` with `@tool(name, description, arguments, given_to=..., commands=...)`, or `command_tool(...)` when it is one command whose every field a model may set. Name every command it runs: the command layer refuses the others. `given_to` is every kind of run unless you narrow it.
- **What a run may do by itself** is `RUN_COMMANDS` (`jess/tools/registry.py`). A command that changes your settings, your scheduling rules, the spending cap or your own events never goes there (D93): propose it as an approval (`jess/commands/proposals/`).
- **What a tool answers** is a Pydantic model. The items and events in it are found by their types and recorded in `run_sources` (`jess/tools/loaded.py`): an answer that names items in a field of a new name adds it to `_ITEM_FIELDS`, and one that holds words someone else may have written has a field `untrusted`. A refusal that says an item's title or notes is a `QuotesItemError`, so it is recorded too.
