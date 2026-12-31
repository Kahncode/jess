"""
Importing from an app you connected (features §4b, tech §4.8), with no code for any one of them.

- `starting`: you ask for it in a chat. `moving`: what happens next, one run at a time, until all of it is read.
- `fetch_run`: the run that reads it, by a script of the library whose only tools are those of `jess.tools.import_apps`:
  they read that one app, and keep what it gives in the import's folder (`kept`). `reading`: one use of a tool there.
- `running`: the script, run in the sandbox. `telling`: what Jess says of what came.
- `writing`: the script, written by a model that gets how the app's answers are built (`shapes`), never what they say.
- `cleaning`: what came over, archived or deleted there with your yes. `cleaning_asked`: what there is to clean up.

What was kept becomes a dump like one you add, and goes on from there (`jess.commands.imports`, `.importing`).
"""

from jess.commands.from_apps import cleaning, fetch_run, moving

__all__ = ["cleaning", "fetch_run", "moving"]
