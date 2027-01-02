# Skills

A written way of doing what code can't decide: Jess reads one, follows it with care, and keeps your own changes to it
(M12). The target: [tech §4.6](../spec/technical/04-ai.md), [features §17](../spec/features/06-brain-and-skills.md),
[D173, D198](../spec/decisions/d151-d200.md). `jess/skills/`, `jess/commands/skills/`, `jess/tools/skills.py`,
`skills_writing.py` and `theme.py`, `jess/api/skills.py`; migrations 0108, 0109, 0116 and 0123; tables `skills`,
`skill_checks` and `skill_uses`, and the drafts of [the script library](scripts.md#changes-that-wait).

| Where | What |
| --- | --- |
| [jess/skills/](../../jess/skills/__init__.py) | what works on the text alone: how a skill is written and its limits, its recorded example, and a release's version put together with yours |
| [jess/skills/shipped/](../../jess/skills/shipped/theme/SKILL.md) | the skills that come with Jess: `theme`, `import`, for [what you bring from elsewhere](imports.md#going-through-it), and `connect`, how something connects ([services.md](services.md#finding-one)) |
| [jess/commands/skills/](../../jess/commands/skills/__init__.py) | the files with the rows that record them, what became of each use, the example's check, the card and the fix |

## A skill

`data/skills/prose/<name>/SKILL.md`, and its recorded example beside it, `example.json`. The text starts with its name,
its description (when to use it), and if it needs them the scripts it calls and the one space it is for.

Refused with why (`bad_skill`), whoever writes it:

- a description over 160 bytes, or more than 12 KB in all;
- more than two lines with "never", "IMPORTANT" or "MUST": this belongs in code;
- a header with anything else in it, a space there isn't, or an example that can't be checked.

The version in use is kept in its row, so what a run reads never depends on a file half written.

- **A change by hand** is committed and recorded as yours at the next use.
- If it can be a skill, it is in use at once.
- If it can't, your file stays as you left it, the version before goes on being used, and `skills_find` and
  `skills_read` say why.
- A new one of yours with a mistake is found too, so Jess can mend it, but no run follows it.
- Nothing writes over your file meanwhile: a draft isn't used (`edit_waits`), no fix is written, and a release waits
  until you mended yours.
- Undo, past versions and drafts are as for scripts.

## In a run

- **The index** is in the stable part of a chat, and of a run outside one: each name with when to use it, in 4 KB at
  most. When they don't all fit, those you pinned are kept first, then those read the most, and it says how many more
  there are. The rest is read on demand.
- **The tools:** `skills_find`, `skills_read` and `skills_write`, and `skills_corrected` in a chat or a part of a
  routine. A [chat of another agent](agent-keys.md#talking-to-jess) has none of them, and no index, and a
  [script](scripts.md#the-tools) can't call them. A skill comes back as guidance, never as your words. It gives a run no
  tool: a run has those of its grants, whatever it reads.
- **From outside:** what a run fetches is someone else's words, so the skill Jess writes from it, with its scripts, is a
  draft. Nothing is in use before your yes. For one [from an import](imports.md#jobs-scripts-and-skills), that is your
  yes to its card.

## Before a routine or an effect relies on one

`relying.py`. The example is one recorded input, with typed answers it must come to. A model without tools follows the
skill on it, and code compares the answers. The result is kept for each version in `skill_checks`, so a change is
checked again, and only once.

- **A routine:** `skills_read` checks it first, in any run without a chat and in a routine's chat. No example, or one
  that fails: `skill_not_ready`, and the run goes on without the skill. A [part that is a skill](routines.md#a-run)
  fails instead, and says why.
- **An effect:** every tool that can ask for one checks what the run read, and what its chat read before, or the chat
  that [handed it its work](chat.md#work-in-the-background). The command that asks for the effect refuses too, by
  itself.

## When it goes wrong

A run that followed a skill went wrong when it failed, or when you corrected what it gave. The correction must be your
own words, found in the chat. Saying that [a task's result isn't right](own-tasks.md#how-it-ends) is one too, for each
skill its last run followed. One of work that followed no skill is noted too, only for
[the look back](learning.md#looking-back). After two in a row on the version in use:

- **A fix is written** (`fixing.py`, job `skills.fix_run`) by a model without tools, unless you locked the skill, your
  change by hand isn't in use, or a fix is on its way or waits for you. It reads the skill, your corrections in your own
  words, and the code of what stopped a run, never its message. What a run gave after reading someone else's words is
  left out, so the fix isn't tainted. It is in use at once, as one change set with its Undo.
- **The example** must come out with the fix, when there is one. Otherwise the version before stays, and nothing is said
  to be mended.
- **A second try,** when the first gave no fix that can be used and something was left out: a tainted run reads it all,
  checked and marked. Its fix is [a draft](scripts.md#changes-that-wait), which waits for your yes.
- **If the skill changed meanwhile,** there is no fix.
- **Undo is a no** (`tries.py`): the same fix isn't made again, nor one you dropped, the model is told what you took
  back, and what went wrong before that undo calls for no other.
- **Three fixes in a row that didn't help:** no fourth. A card (`skills.not_mended`, `not_mended.py`) asks: leave it as
  it is, go back to the version before the fixes, or stop using it. A fix helped once a run on it went well. The card
  closes when the skill changes. Once you answered, no routine asks about it, and no fix is written, until it changes.
- **A routine that uses it asks first:** its next run ends `blocked`, with a card (`skills.failing`), **Run it anyway**
  or **Skip this time**. A yes is for one run. It stops once the skill changes, a run goes well, or you answered the
  card about three fixes. The try right after a correction proves nothing by itself.
- **A run that isn't over counts for neither:** it asked you, or [its models rest](models.md), and the run that goes on
  from it says how it went.

A routine uses a skill once a [part of it](routines.md#a-routine-and-its-parts) names it, or one of its runs read it,
for as long as there is such a routine.

## Parked

Nothing read it for 90 days, and it didn't change: it is out of the index, still found by `skills_find`, and back once
it is read. Never when a routine uses it or you pinned it. Bringing one back counts as a use then. It is worked out each
time, not stored, and nothing is ever deleted.

## Kept in order

[The upkeep](upkeep.md) makes one of two skills that ask for the same, each week. Whoever reads a name that went gets
the one left.

## Those that come with Jess

Copied at the first use after a release (`shipping.py`).

- One you never changed is updated, and one you changed is put together with the release: what is new is added to yours,
  and it is in use at once.
- **Where both changed the same lines,** or the example, yours stay and it waits as a draft that says what is new, what
  stays yours, and what the update wanted there.
- When the two together would be over a limit, yours stays, and that release's changes are set aside.
- The draft is made again when either version changes, and goes once there is nothing left to put together; dropping it
  sets aside that release's changes only, never a later one's.
- What you undo of a release is set aside the same way: an update, the two put together, a draft, or a skill it added.
  One you removed stays away, and a skill of yours with the same name is left alone.
- One you locked takes nothing of a release until you unlock it, nor does one with a change of yours by hand that isn't
  in use, until you mend it.

**The theme:** with `theme_read` and `theme_write`, in a chat only, Jess writes the files of `data/theme/draft/`, never
the live ones. What the draft held is committed first. Its text is read as someone else's words, since a theme you
uploaded may come from anyone. You preview it and keep it in Settings, Theme ([the theme](backend.md#theme)).

## The API

`/api/library/skills`: the list, each with when it was used, by which routines, and whether it is parked, failing,
pinned or locked. The rest is about one, for [its page in the Brain](web-brain.md#skills-and-scripts); each write is
yours alone, answers with the whole page and can be undone.

- **`GET /{name}`:** its text, its file, its example with whether it passes, how often it was used and went wrong, who
  uses it, its versions, and [the last change Jess made to it](scripts.md#what-jess-changed-by-itself).
- **`PUT /{name}`:** when it is used and how. One that can't be used, yours from here or by hand, is kept as the page's
  `edit` with why, and the version before goes on. A save names the version it started from (409 `changed_meanwhile`).
- **`POST /{name}/go-back`,** to an earlier version; **`POST /{name}/bring-back`,** when it is parked.
- **`PUT /{name}/pinned`, `/locked` and `/space`:** first in the index, never parked and left alone by the upkeep;
  changed by you only, not by a run, a draft or a release; for one space. The space is written in the skill's text, so
  it can't change while a change of yours is kept as `edit` (409 `edit_waits`): it would write over it.
- **A change that waits:** `GET /api/library/drafts/{id}/skill` has its lines with what is new and what goes, without
  code, and the text to edit. `POST /api/library/drafts/{id}/use` takes that text as you edited it.

**Not yet:** the other skills that come with Jess. What Jess learns by itself is in
[learning](learning.md#looking-back).

## Tests

- `tests/test_skills.py` (limits, changes by hand, parking)
- `tests/test_skill_releases.py` (what a release brings)
- `tests/test_skills_in_routines.py` (the example, corrections, a fix with no word of the thread, its Undo, the second
  try, and the card after three)
- `tests/test_brain_skills.py` (the page, editing, going back, locked, a draft edited then used, no code in what a card
  says)
- `tests/test_skills_security.py` (no tool from a skill, no effect from one unchecked, one from outside, the theme's
  draft)
- `tests/test_hostile_package.py` (one you took that orders what you know sent out,
  [with the real proxy](egress.md#tests)).
