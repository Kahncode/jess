"""
The models Jess thinks with (tech §4.3): the provider's key, its list with prices, and which model each role uses.

- `key`: OpenRouter's key, its secure field and its test call.
- `prices`: the models there are with their prices, read every day.
- `speech`: those that transcribe, read with them; `voices`: those that read aloud. `listing`: reading and keeping a list.
- `roles`: the main and the cheap model you picked, and a role's own.

No model's name is in the code. Calling one is `jess.ai`'s, and paying for it `jess.commands.costs`'.
"""

from jess.commands.models import key, listing, prices, roles, speech

__all__ = ["key", "listing", "prices", "roles", "speech"]
