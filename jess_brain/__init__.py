"""
The `brain` container (tech §6.2, D137): GBrain, which finds pages of the brain, and the program that keeps it running.

Its own image, of the standard library alone: it imports nothing of Jess. It holds no key, only the token it shares
with `jess`, reads `data/` without writing it, and reaches nothing but `jess`. Everything it keeps is in `index/`,
which can be deleted at any time.

- `keeper`: builds the index when it is missing or its model changed, and starts GBrain again when it stops.
- `gbrain`: GBrain's commands and its settings. `jess`: what is asked of `jess`. `door`: what `jess` may ask here.
"""
