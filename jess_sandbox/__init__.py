"""
The `sandbox` container (tech §1.6, D169): it runs programs for Jess, each apart from the others with bubblewrap.

Its own image, and the standard library alone, but for what the runs may import. It imports nothing of Jess but the
frames of their connection (`shared.sandbox_frames`). It mounts nothing of the user's and holds one secret, the token `jess` calls it with.

- `checks`: the settings it must have to start. `service`: what `jess` may ask. `places`: how many runs at once.
- `session`: one run over its connection. `confine`: bubblewrap's command. `inside`: what starts the program, in there.
"""
