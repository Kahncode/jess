"""
What you add, typed, spoken or shared (features §5, tech §1.16), kept until it is sorted.

- `views`: a capture as the API shows it, and reading them.
- `files`: the folder of the recordings and pictures, with the check of what each really is.
- `queueing`, `sorting_run`: the job that sorts one, and the run that reads it with a model.
- `interpreting`, `knowing`, `matching`: what the model is told and answers, and what may be the same thing.
- `reading`, `placing`, `sorting`: how a thing was read, and what it becomes.
- `asking`, `proposing`, `review`: the questions, what you accept, leave out or change, and the review of it all.
- `adding`: a line, a text or a file, stored once under the id its device gave it.
- `changing`: the text you read first, try now, delete.
- `sound`: a recording cut in pieces a provider can answer in time.
- `transcribing`: the job that turns a recording into text, and the one that deletes the files no longer needed.
"""

from jess.commands.captures import (
    adding,
    asking,
    changing,
    files,
    proposing,
    review,
    sorting,
    sorting_run,
    sound,
    transcribing,
    views,
)

__all__ = [
    "adding",
    "asking",
    "changing",
    "files",
    "proposing",
    "review",
    "sorting",
    "sorting_run",
    "sound",
    "transcribing",
    "views",
]
