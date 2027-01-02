"""
The models Jess thinks with (tech §4.3): the places they come from, their lists with prices, and which each role uses.

- `places`: OpenRouter, OpenAI and Anthropic; `key`: their keys, the secure fields and the test calls.
- `prices`: the models there are with their prices, read every day.
- `speech`: those that transcribe, read with them; `voices`: those that read aloud. `listing`: reading and keeping a list.
- `daily`: the routine that reads them.
- `look`: the monthly look at models, and yours that end; `comparing`: what is worth changing to; `suggesting`: its cards.
- `picks`: the lists you picked, in order; `roles`: which one a role uses; `choosing`: the commands that change them.
- `rests`: what is at its limit or down, and until when.

No model's name is in the code. Calling one is `jess.ai`'s, and paying for it `jess.commands.costs`'.
"""

from jess.commands.models import choosing, daily, key, listing, look, prices, roles, speech, suggesting

__all__ = ["choosing", "daily", "key", "listing", "look", "prices", "roles", "speech", "suggesting"]
