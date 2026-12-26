"""
The people and companies around you, as code acts on them (features §16c, tech §2.2, D140).

Each has a page in the brain, whose commands create, rename and delete them (`jess.commands.brain.named`).

- `views`: a person and a company, as the app shows them. `naming`: who a name said in words is, if it is one of them.
- `companies`: the company a person is with. `addresses`: where they can be reached, known or only claimed.
- `hours`: when a person can be reached. `items`: who an item is with, and whether it needs to reach them.
"""

from jess.commands.people import addresses, companies, hours, items

__all__ = ["addresses", "companies", "hours", "items"]
