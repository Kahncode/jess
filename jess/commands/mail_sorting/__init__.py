"""
Sorting new mail (features §14, D144): which emails need you, and what each calls for.

- `reading`: what the model is told of a few emails, and its typed answer.
- `waiting`: the emails still to sort, each sorted once.
- `learning`: "It matters" and "It doesn't matter", and those the next sorting is given.
- `proposing`: the tasks found, on one card for each thread.
- `sorting_run`: the run that reads them, tainted and with no tools.
- `letting_in`: reading anyway one that seemed to give Jess orders.
- `filing`: archiving and labelling, asked once a day, or done at once where you allowed it.
- `daily`: the card with the day's mail, while it learns.
- `routine`: "Sort new mail", every 15 minutes.
- `views`: what it did with each email.
"""

from jess.commands.mail_sorting import daily, learning, letting_in, proposing, routine, sorting_run

__all__ = ["daily", "learning", "letting_in", "proposing", "routine", "sorting_run"]
