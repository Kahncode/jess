"""
The providers of your accounts, behind Jess's own typed interfaces (tech §5.1, D67).

- `problems`: every way a provider can fail, typed, and what each means for the connection.
- `calendars`: the interface for calendars, with its own types, `events`, what one holds, and `writing`, what Jess writes in one. Mail and files join it, each its own.
- `contacts`: the interface for contacts, for now whether they can be read.
- `link`: how an adapter reaches its provider: through the broker of `secrets`, never by itself.
- `registry`: the adapter of a connection. The only module that imports one: CI refuses any other (`pyproject.toml`).
- `google`: the Google adapter, on its REST APIs. Only it knows Google's addresses, fields and errors.

Any adapter passes the contract tests of `tests/calendar_contract.py`.
"""
