# Runs of agents and their tools

A model's or an agent's run (tech §1.5, §1.8) works under a lease, which Stop cuts (`jess/commands/runs/leases.py`, `stopping.py`). [As built](../as-built/runs.md) has what each part does.

```python
@agent_job(name="quotes.compare")  # its job: many short transactions, under the worker's cap on agent runs
async def compare(held: HeldRun) -> Outcome | Parked:
    task = AgentTask(Role.RESEARCH, prompt("compare", "Jess"), "Compare the quotes", Compared, to_outcome)
    return await in_background(held, task)


new = NewRun(RunKind.AGENT, "background", grants=grants_for(RunKind.AGENT, "background"))
await queue_run(session, compare, new)
```

- **Everything a run does goes through its `HeldRun`:** `held.work(commands).transaction()` for the database, `held.client` for `secrets`. Both carry its fence token, and raise `RunStoppedError` once it isn't current: let it through, never catch it to go on. `held.record` is only for what Jess notes about the run, such as its events and its cost.
- **Never hold a transaction while a model answers.** Stop waits for a commit under way, and for nothing else.
- **The loop is `AgentLoop`** (`jess/agents/loop.py`), for a chat's turn and, through `in_background`, for a job. Never call Pydantic AI's agents beside it, except `structured` (`jess/agents/structured.py`) for one typed answer without tools. A new prompt is a file in `jess/agents/prompts/`, in the words of the [voice guide](../brand/voice.md).
- **A question ends a job's run:** `in_background` returns `Parked` when a tool asked you something, and your answer starts the same job again from there, so return it as it is. What a run does before it asks isn't done again ([as built](../as-built/chat.md#questions)).
- **One change set for a turn:** each command a run executes adds to it, and its sub-runs' too. A command whose `apart` is true, which asks you something, has its own.
- **A new tool** is a function under `jess/tools/` with `@tool(name, description, arguments, given_to=..., commands=...)`, or `command_tool(...)` when it is one command whose every field a model may set. Name every command it runs: the command layer refuses the others. `given_to` is every kind of run unless you narrow it. `waits=True` is for one that raises a card and answers with its `decision_id`: the loop ends there, and the model gets your answer as its result.
- **A tool that raises a card** gives the card's id as its `Result`'s `decision_id` too. It is kept with the call (`tool_calls.decision_id`), and is how a chat finds the approvals it asked for.
- **What a run may do by itself** is `RUN_COMMANDS` (`jess/tools/registry.py`). A command that changes your settings, your scheduling rules, the spending cap or your own events never goes there (D93): propose it as an approval (`jess/commands/proposals/`).
- **What a tool answers** is a Pydantic model. The items and events in it are found by their types and recorded in `run_sources` (`jess/tools/loaded.py`): an answer that names items in a field of a new name adds it to `_ITEM_FIELDS`, and one that holds words someone else may have written has a field `untrusted`. A refusal that says an item's title or notes is a `QuotesItemError`, so it is recorded too.
