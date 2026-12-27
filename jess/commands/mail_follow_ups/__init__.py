"""
Following up on emails (features §13, D143): someone who doesn't answer is asked again, once, when it is time.

- `condition`: the check "a reply arrived on this thread", for reminders and follow-ups.
- `following`: the threads followed, and your labels on them. `waits`: the tasks that wait on someone.
- `standing`: how long each has waited, and until when, worked out each time.
- `asking`: which of your emails ask for something. `chasing`: the run that writes the follow-up, and its card.
- `keeping`: what became of each, after each read of a mailbox. `routine`: when it is time.
- `answers`: a task that waits no more. `closing`: a task done by your own answer.
- `views`: the lines in Automations.
"""

from jess.commands.mail_follow_ups import answers, asking, chasing, closing, condition, keeping, routine, views

__all__ = ["answers", "asking", "chasing", "closing", "condition", "keeping", "routine", "views"]
