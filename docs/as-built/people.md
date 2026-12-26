# People and companies

Who is around you, where and when they can be reached ([features §16c](../spec/features/06-brain-and-skills.md), tech §1.5, §2.2, §3.6; D139, D140; migration 0062). Part of the [backend](backend.md); in the API only: there is no screen yet. `jess/commands/people/`, `jess/db/people_models.py`, `jess/api/people.py`.

## One for each page

`people` and `organisations` have one row for each [brain](brain.md) page of that kind, tied to the page's own row. The page's name is their name, and there is no other way to add, rename or delete one, so the two can't part. A [run](brain.md#in-runs) may make a page, so one that read someone else's words may have given the name: it is then [marked](outside-words.md) in what tools answer.

- **From either side:** the brain's commands write the row with the page, in the same change set, and the API of people runs those commands. A page made, renamed or deleted by hand is followed when the [outside edits](brain.md#files-commits-and-undo-together) are recorded.
- **Renaming keeps everything:** tasks, hours, addresses and company are tied to the row, which stays. Their page's frontmatter holds the row's id (`jess_id`, `identity.py`), so a file renamed by hand is still theirs, even with nothing written in it. Jess writes it when the page is made, or found made by hand; a copy of a page gets its own, and a save can't change it. Without an id, a file that is gone and a new one are the same page when their text is the same, or at least half of their words, and no other file could be it.
- **Deleting** a person's page deletes their addresses, their hours and who items are with; a company's leaves its people with no company. Undo brings it all back.
- **The same name** is allowed, in two folders: they are two people, told apart by their id everywhere.

A page from before migration 0062 gets its row when it next changes, by a command or by hand.

## Known or claimed

An address (`contact_addresses`: `email`, `phone`, `slack`, `whatsapp` or `linkedin`) and a person's hours say who claims them (`claimed_by`), or nothing once they are your word.

- **Only you make one known:** the commands that do are `only_yours`, so the command layer refuses them to Jess (`only_yours`), whatever run asks. What is read from outside goes through `people.claim_address` and `people.claim_hours`, which no route or run uses yet.
- **A claim counts for nothing:** `is_known` (`addresses.py`), the check of who is known, which nothing that sends uses yet, says no, no recipient is [matched](effects.md#pages-of-the-brain) by one, and claimed hours are left out of planning. A run is told only that there are hours to confirm.
- **Confirming** hours takes the id of the claim you saw: a newer one has another id (`404 claim_not_found`). An address already known stays so when it is claimed again.

## When they can be reached

A person's `opening_hours`, in their own time zone. They count for an item only with "needs to reach them" (`items.reach_people`, off at first), and then all its people's do: [when it can happen](scheduling.md) is where they all meet your windows. Someone without hours limits nothing. When there is no time in common, `unmet` says it is a `person`, and `people` names them with their hours; a [replan](scheduling.md#replanning) keeps it with what didn't fit.

An item under another doesn't take its people from it.

## Names said in words

`naming.py`: "Marta" is Marta Silva while she is the only one whose name has it. A name nobody has, or several do, links nobody.

- **[Sorting](captures.md):** the model gives the names said and whether the thing needs to reach them, and code finds who they are. The model isn't told whom you know. A name that is nobody's stays in the text. A task there already that is with someone keeps its people.
- **[Runs](runs.md), a chat's included:** `people_find`, `items_create` with `people`, and `items_set_people`, which changes nothing when a name isn't surely someone and answers who it may be. In a chat or a [ritual's part](rituals.md#what-a-part-may-do) alone, `people_propose_hours` asks with a card (`proposals.person_hours`), and your yes sets exactly those hours.

## API

Under `/api`, each write with its undo:

| Route | Command |
| --- | --- |
| `GET`/`POST /people`, `GET`/`DELETE /people/{id}`, `PUT /people/{id}/name` | `brain.create_page`, `brain.delete_page`, `brain.rename_page` |
| `PUT /people/{id}/company` | `people.set_company` |
| `PUT`/`DELETE /people/{id}/hours` | `people.set_hours`, `people.remove_hours` |
| `POST /people/{id}/hours/confirm`, `DELETE /people/{id}/hours/claim` | `people.confirm_hours`, `people.remove_hours` |
| `POST /people/{id}/addresses`, `POST /companies/{id}/addresses` | `people.add_address` |
| `POST /addresses/{id}/confirm`, `DELETE /addresses/{id}` | `people.confirm_address`, `people.remove_address` |
| `GET`/`POST /companies`, `GET`/`DELETE /companies/{id}`, `PUT /companies/{id}/name` | as for people |
| `PUT /items/{id}/people` | `items.set_people`: who it is with, and whether it needs to reach them |

Tests: `tests/test_people.py` (pages and people kept as one, claims, two of the same name), `tests/test_people_hours.py` (a call only where everyone can, over clock changes, and the reason it isn't planned), `tests/test_sorting.py` and `tests/test_run_tools.py` (names).
