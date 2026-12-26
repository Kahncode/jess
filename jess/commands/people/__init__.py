"""
The people and companies around you, as code acts on them (features §16c, tech §2.2, D140).

A company has a page in the brain, whose commands create, rename and delete it (`jess.commands.brain.named`). So does a
person once there is something to say about them (D146); until then they are added, renamed and deleted by `persons`.

- `views`: a person and a company, as the app shows them. `naming`: who a name said in words is, if it is one of them.
- `companies`: the company a person is with. `addresses`: where they can be reached, known or only claimed.
- `from_mail`: those you wrote to, added from what you sent; `looking_back`: as far back as you chose. `alike`: an
  address that may be taken for a known one. `joining`: one person who was there twice.
- `history`: when you were in touch with whom; `answering`: read, with how long someone takes to answer.
- `in_touch`: the rhythm you choose for a person, and its follow-up; `touch_routine`: what looks for those due.
- `hours`: when a person can be reached. `items`: who an item is with, and whether it needs to reach them.
"""

from jess.commands.people import (
    addresses,
    companies,
    from_mail,
    hours,
    in_touch,
    items,
    joining,
    looking_back,
    persons,
    touch_routine,
)

__all__ = [
    "addresses",
    "companies",
    "from_mail",
    "hours",
    "in_touch",
    "items",
    "joining",
    "looking_back",
    "persons",
    "touch_routine",
]
