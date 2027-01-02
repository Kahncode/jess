# The upkeep of scripts and skills

What Jess wrote for you, kept small, tested and up to date without you (M12). The target:
[tech §4.6](../spec/technical/04-ai.md), [features §17](../spec/features/06-brain-and-skills.md),
[D198](../spec/decisions/d151-d200.md). `jess/commands/upkeep/`; migration 0116; table `library_looks`. It works on
[the script library](scripts.md) and [the skills](skills.md).

## When

The routine `library.upkeep`, Sundays at 04:00 [where you are](trips.md). The setting `upkeep`
(`GET`/`PATCH /api/settings`, or asked in a chat) is `weekly`, `monthly` (the first Sunday) or `off`. It turns on by
itself, with a first look, once there is a script or a skill of yours and a key for the models.

Two runs, one after the other: `library.upkeep_scripts_run`, then `library.upkeep_skills_run`. Neither has a tool. They
write to one change set, so all they did is one line in Activity with its changes, and one Undo.

- **Code looks, a model is asked only with a reason.** Each version looked at is noted in `library_looks`, by its hash.
  A week with no change calls no model. The packages and the checks are looked at each time, without one.
- **A few at a time:** 4 modules or 3 skills at most in one call, never the whole library.
- **Its own limit** is $1 each time, for both runs, besides [your limits](models.md) on what models cost. What is left
  waits for the next time, as does what failed.
- **What an Undo brought back** isn't changed again until it changes.

## Scripts

`scripts_run.py`, in this order:

1. **Packages:** the newest versions that may be taken ([a week old, without a known hole](scripts.md#packages)). When a
   script no longer passes with them, a model mends its code, or they are left out. Each set of versions is tried once,
   so what you undid stays undone until there are newer ones; one that the limit stopped is tried again. Whenever the
   newest are left out, those in use are looked up again: one that isn't safe any more is a failure in Activity, each
   time.
2. **What fails its checks** is mended (`mending.py`), a part at a time, and everything is checked again after each part
   that is used. Until everything passes, nothing else is changed. A part that only passes with others still to mend
   waits for them in the same run, and all are used together. What still fails is tried again the next time; so is a
   part that waited when the run stopped, as nothing of it is kept.
3. **What code finds out of order** (`scripts.py`, `alike.py`): functions that are nearly the same in two modules,
   whatever they call their values; a function of a module's own that nothing names; a module over 300 lines.
4. **What nothing used for 90 days,** nor changed, goes, at most 5 a week and once each, so one you brought back stays.
   Used is run, imported by a script, named by a skill in use, or, for a routine there still is, once run for it or
   named by a part of it. What a new instance starts with never goes so.

**What changes what a script does** (`same.py`) is used at once too, once its checks pass: it needs a new test, or a
changed one, of something there was, and is said for you in plain words, with one example before and after.

- Code decides whether a change is one: a test that isn't there word for word, or a script that says, takes, gives or
  needs something else, or other packages asked for.
- A script that came with Jess has nothing recorded of what it takes and gives until it is checked here: it counts as
  changed only when it, or a module it uses, is.
- **No script gets a tool, a host or a key** it didn't have: that is refused.

## Skills

`skills_run.py`: each skill that changed, with those near it by when they are used or what they say, for the same space.

- **Two that ask for the same become one** (`skills.merge`) once the recorded example of each, where it has one, comes
  out under the text that stays.
- **The one that went** keeps its row, with the name of the one left (`merged_into`). A routine whose part names it, a
  run or a chat that reads it gets the one left, which has its uses and its routines too.
- **Any other change** is used once the skill's example, when it has one, comes out under it, and is said in plain
  words.
- **What code can do of it** goes in a new script, without a package, a tool, a host or a key. It is written once the
  example comes out under the text that calls it, and used once it passed its checks.
- **The unused** are [parked](skills.md#parked) by themselves, and left alone here.

## Left alone

- **Pinned** by you: never touched by the upkeep. **Locked:** no run changes it or limits it to a space, whoever asked,
  and no release (409 `locked`). Only you do. A script is kept so with its tests. Both are
  [on its page](web-brain.md#skills-and-scripts): `PUT /api/library/scripts/{name}/pinned` and `/locked`, and the same
  under `/api/library/skills/`.
- What you changed by hand and isn't in use, whose name no new module takes either, the skills that come with Jess, your
  [planning rules in your own words](scheduling.md), [the readers of files](sources.md#any-other-kind) and
  [the scripts that read an app for an import](imports.md#from-a-connected-app).
- [The scripts that watch](watching.md#the-script): they may hold words of a page, so no model is shown one, nor what
  the checks say when one fails.

**Settings,** [Skills and scripts](web-brain.md#settings-skills-and-scripts), has how often it runs. What it changed is
in Activity, before and after, and on each page.

## Tests

`tests/test_upkeep.py`: a merge of two helpers with the real checks, then its Undo; and with a stand-in for them, a
change of what a script does, what you keep, a routine whose skill was merged, the limit, and what each run may do.
`tests/test_upkeep_mending.py`: many scripts that fail, mended in parts, newer packages that are undone or left out, and
what isn't Jess's to write over. `tests/test_library_packages.py`: the newest packages.
