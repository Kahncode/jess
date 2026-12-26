"""
Other people's words (tech §1.3, §4.4): marked wherever a model reads them, and checked for orders before.

- `markers`: the marks around such a text, which nothing in it can close.
- `sources`: whose words each part of a tool's answer holds. What isn't declared there is someone else's.
- `gate`: what every such text goes through on its way to a model: checked once, then marked, or held back.
- `classifier`: the call that looks for orders. `reader`: the run that turns a text from outside into a typed report.

What was checked, and the card "Prompt injection warning", are in `jess.commands.injection`.
"""
