"""
Writing and sending emails (features §14, D142): a draft in Gmail and on its card, sent only as you allow.

- `wanted`: what an email is asked to be, and whom it goes to, as code finds it.
- `knowing`: what the writer is told of whom and what the email is about, each noted as the run's source.
- `drafting`: the typed answer of the model that writes. `writing`: from what is asked to the one draft there is.
- `sending`: the effect that sends a draft exactly as it was approved. `offering`: its card, or the one of a draft you
  send yourself.
- `replies`: whether Jess may write a reply, asked once for each thread. `reply_run`: the run that writes it.
- `following`: a draft you edited, sent or deleted in Gmail. `leaving`: one you said no to.
- `learning`: what you changed in a draft you sent.
- `hand_off`: a message Jess can't send, on a card that opens the app that does.
"""

from jess.commands.mail_replies import following, hand_off, learning, leaving, offering, replies, reply_run, sending

__all__ = ["following", "hand_off", "learning", "leaving", "offering", "replies", "reply_run", "sending"]
