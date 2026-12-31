"""Gives the message to paste into another assistant, so that it exports all it holds as one zip file."""

from typing import Annotated

from pydantic import BaseModel, StringConstraints

_MESSAGE = """\
I am moving to another assistant. Please export everything you hold for me, so that nothing is lost. Change and delete \
nothing here, and don't stop anything that runs.

Make one zip file, with these things where you have them:

- Tasks, reminders and lists, the paused ones too: each with its title, notes, date, repeat, priority, labels, project, \
steps and state. A CSV or JSON file is best.
- What runs by itself: each job with its schedule, what it does, its full instructions, and whether it is on.
- Your instructions for each kind of work, such as skills, templates and saved prompts, in full.
- Scripts and programs you wrote or use for me, with what they need.
- All you remember about me, my work, and the people and projects I deal with.
- Notes and documents you keep for me.
- How I asked you to work with me: my rules, preferences, working hours and tone.
- Your settings and connected services: their names and what they are for.

How to write it:

- Any structure is fine. Keep the files as they are rather than summing them up, and keep the original wording.
- Keep the id of each thing where it has one, so that a later export can be compared with this one.
- Write dates as 2027-01-31, and say the time zone of the times.
- Put no password, key, token or other secret in it. Write the name of each and what it is for instead.
- Add a README.md, in {language}: what each folder and file is, what is still in use and what is old, how things depend \
on each other, and what you could not export and why.

If you can't make a zip file, give me the files one after the other, each with its name. When you are done, tell me how \
many of each kind of thing are in it.\
"""


class Given(BaseModel):
    # The one the user reads: for what is written anew
    language: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)] = "English"


class Answer(BaseModel):
    message: str


def run(given: Given) -> Answer:
    return Answer(message=_MESSAGE.format(language=given.language))
