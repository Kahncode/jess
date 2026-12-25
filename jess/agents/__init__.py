"""
The agents (tech §4.1, §4.2): the loop of a model with tools, on Pydantic AI, over Jess's own model client and tools.

- `loop`: one agent's run: requests, tool calls, what you say meanwhile, and its output, checked, asked again once.
- `toolset`: the run's tools as the library sees them. `waiting`: when one of them asks you something.
- `structured`: one typed answer, with no tools. `markers`: the dates, times and amounts in a text for the screen.
- `prompts`: the prompts, one file per kind of job. `history`: what was exchanged, as it is stored.
- `background`: an agent's job, which ends when it asks you something, and goes on from your answer.
- `tracing`: the OpenTelemetry export, off unless set.
"""
