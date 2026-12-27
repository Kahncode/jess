"""
Your mail (tech §5.1, D141, D142): read as it arrives, with only what you allowed, and Jess's drafts in your mailbox.

- `choosing`: what Jess may do in an account's mailbox.
- `opening`: an account's mail, for whatever reads it: the only way in.
- `setup`: Jess's labels made or found again, and the send probe.
- `finding`: each new email, kept once: its ids, people, subject and date, never its text.
- `polling`: the job that looks for them, every minute or two.
- `markers`: the change marker of the routines that read mail.
- `organizing`: archiving emails and labelling them, as effects (`organizing_effects`); `moves`: what was moved, and its undo.
- `showing`: one email as it is in the mailbox now, for you to read beside a card.
- `drafts`: a draft written, changed and deleted, never over an edit of yours.

Only `choosing` and the record of a move are commands: the rest follows the provider.
"""

from jess.commands.mail import choosing, drafts, finding, markers, moves, opening, organizing, polling, setup, showing

__all__ = [
    "choosing",
    "drafts",
    "finding",
    "markers",
    "moves",
    "opening",
    "organizing",
    "polling",
    "setup",
    "showing",
]
