"""
Reading a file to text (tech §2.9, D149): `parse`, in a process of its own that can do nothing but compute.

A file from a stranger may attack the program that opens it. So this process never opens one: it starts another for
each file, with an empty environment and the file alone, which gives up the network, files and processes before it looks
at the first byte (`confine`), and which is killed past its limits. What comes back is checked as someone else's.

- `model`, `parent`: what is asked and answered, and starting the process.
- `child`, `confine`, `probe`: the process, what it gives up, and the check that it did (`python -m jess confined`).
- `archives`, `unpacking`, `sifting`, `keys`: a dump (tech §4.8), its archives unpacked and what is in each file, without
  what looks like a secret. The first is the worker's side.
- `kinds`: what a file is, by its content. `pdf`, `office`, `sheets`, `mail`, `words`: reading each. `budget`: the limits.
- `shapes`: how a file of any other kind is built, for the reader Jess writes (`jess.commands.readers`).
"""

from jess.parsing.model import Limits, Parsed, ParseError, Part, Picture
from jess.parsing.parent import parse

__all__ = ["Limits", "ParseError", "Parsed", "Part", "Picture", "parse"]
