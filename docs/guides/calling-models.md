# Calling a model

Part of the [backend conventions](backend.md). How prices, the ledger and the limits work:
[as built](../as-built/models.md).

Every call goes through `jess.ai.client.ModelCalls`, which gives Pydantic AI a model for a role and a purpose:

```python
calls = ModelCalls(database, held.client)
model = await calls.model(user_id, Purpose(Role.CLASSIFIER, item_id=item_id, run_id=run_id))
answer = await structured(model, prompt("sort", "Jess"), text, Sorted)
```

- **One typed answer** is `structured` (`jess/agents/structured.py`): one that doesn't fit its type, or your own check
  (`problem`), is asked again once, then it is an `InvalidOutputError`. `settings` bounds what it writes, or turns
  reasoning off. An agent with tools goes through [the loop](agent-runs.md).
- **A new kind of run** reads [how to work with you](../as-built/agreement.md): add `how_to_work(session, space_id)`
  (`jess/commands/agreement/texts.py`) to its instructions, read once for the run, then the core facts (`core_facts`,
  `jess/commands/brain/core.py`), recorded as its source with `CORE_LOADED`. `in_background` does both itself.
- **Never build a model another way:** the transport under it (`jess/ai/transport.py`) is what reserves each request in
  the ledger before it leaves, sends it through `secrets`, and settles it. No model's name is in the code: a job names
  its `Role`. Only the [model benchmark](model-benchmark.md), outside Jess, puts a transport of its own under the same
  model (`model_over`).
- **Someone else's words** never go in a prompt as they are: they go through the gate or the reader
  ([Words from outside](agent-runs.md#words-from-outside)).
- **The purpose** says what the cost is charged to. An item gives its space and its projects; a routine's call names the
  routine, or its limit doesn't hold it.
- **A run's calls** go through its `held.client` ([runs](agent-runs.md)), whose lease `secrets` checks before it sends
  one. A call of a stopped run raises `RunStoppedError` and costs nothing: let it through. Outside a run, give the
  process's own client.
- **Background or typed (D99):** a call is a background run's, and refused at a limit (`OverLimitError`), unless it is
  given a `TypedTurn` (`jess/ai/typed.py`). import-linter lets only the client, `jess/ai/speech.py`, the chat's turn
  (`jess/chat/turn.py`) and the transcription of your recordings (`jess/commands/captures/transcribing.py`) import that
  module, and nothing else ever is added.
- **Speech** goes through `SpeechCalls` (`jess/ai/speech.py`) instead, one short piece of sound at a time, paid from the
  same ledger and with the same failures. Only the captures' job calls it ([as built](../as-built/captures.md)).
- **Embeddings** go through `EmbeddingCalls` (`jess/ai/embeddings.py`), always as background calls. Only the API's
  address for the `brain` container (`jess/api/brain_relay.py`) calls it ([as built](../as-built/models.md)).
- **Reading aloud** goes through `ReadingCalls` (`jess/ai/reading.py`), a background call whose sound is passed on as it
  comes: close what it gives, whatever becomes of it, since that settles it. A screen puts `<Listen>` on a text instead
  ([front end](frontend.md#listen)).
- A model of another kind that answers whole is called the same way as speech and embeddings, through `PrivateCalls`
  (`jess/ai/private.py`), which asks for zero data retention, reserves and settles.
- **Failures** are `ModelCallError`s, one class for each way to fail (`jess/ai/failures.py`); `again` says whether the
  same call may work later, and `passes_on` whether the next model of the list goes on. That is done below the caller
  ([as built](../as-built/models.md)); nothing else is retried there. When all its models rest it is a
  `ModelsRestError`, with when the first is back: a job through `in_background` or `attempt` then waits by itself,
  unless its task says `parks=False`.
- **A new place** is a `ModelPlace` (`jess/ai/places/`), its `About` and its host in `PLACE_HOSTS`. Nothing else names
  one.
- **No transaction stays open around a call:** it opens its own short ones, so use a `long_job`. Give an agent its own
  `max_tokens` when it writes little: it bounds what is reserved.
- **Tests** use `model_desk` (`tests/model_desk.py`): the real `secrets` over HTTP, with the fake OpenRouter of
  `tests/fake_openrouter.py` beyond it. `tests/fake_makers.py` has OpenAI and Anthropic. After a failure, a test that
  calls the same model again first calls `desk.wake()`.
