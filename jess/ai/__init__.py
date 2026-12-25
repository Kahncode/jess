"""
Calling a model (tech §4): through `secrets`, which holds the key, and paid for before it is sent.

- `client`: a model for Pydantic AI, for a role and a purpose (`ModelCalls`).
- `transport`: each request reserved in the ledger, sent through the broker, and settled from what came back.
- `metering`: what a request may cost, and what its answer says it did.
- `failures`: one error for each way a call can fail.
- `typed`: what marks a call as a message you typed. Only the chat turn may import it (`[tool.importlinter]`).
"""
