# Learning from its work

What is repeated is kept, once you say so. What breaks is mended without asking you about code. And Jess looks back on
its work for one thing to do better (M12). The target: [tech §4.6](../spec/technical/04-ai.md),
[features §2](../spec/features/00-overview.md), [D161, D164, D170 and D171](../spec/decisions/d151-d200.md). Migrations
0113 and 0119; tables `script_repairs`, `asked_tasks` and `look_backs`, which are bookkeeping: they are in no change
set.

| Where | What |
| --- | --- |
| [jess/commands/repairs/](../../jess/commands/repairs/__init__.py) | a script that breaks: what is told of it, the run that mends it, the card after 3 tries, and the planning rules |
| [jess/tools/scripts_mending.py](../../jess/tools/scripts_mending.py) | the same for a script a run started, and going on with its work |
| [jess/library/](../../jess/library/__init__.py): `crashes.py`, `shapes.py`, `mended.py` | on code and data alone: where it broke, how the data is built, and what a fix may be |
| [jess/commands/repeats/](../../jess/commands/repeats/__init__.py) | what you ask for again, and the question that offers to keep how it is done |
| [jess/commands/looking_back/](../../jess/commands/looking_back/__init__.py) | looking back on work once it is over |

## Code for one run

The instructions of a chat, of work in the background and of a routine's part say that what has one right answer is
code's: look for a script first, or else write code for this alone with `code_run`. That code ends with
[its run](workspaces.md). What a routine you ask for needs is written with it, without a question.

## The second time

- **By code first** (`noting.py`), in the transaction that keeps a reply in one of your own chats. It counts when the
  turn took two tool calls, or ran code, and used no script or skill. Your own words are kept with the names of the
  tools, and compared with the 200 last ones that share a word and a tool. Alike is two words in common and half of the
  shorter request. Nothing alike costs nothing. Words in common never settle it: a request like one you already answered
  for is asked about too. It is compared with two at most, the nearest first: one you answered for, and one you didn't.
- **Then a model** (`same_task.py`, the job `chats.same_task`, the `classifier` role) says whether it is the same task
  as one before, and the form: a script, a script with a short skill, a skill, or nothing worth keeping. It has no tool,
  and reads your own words alone, so nobody else's can raise a question.
- **The question** (`offer.py`, the card `chats.keep_how`), under the reply: "Make this a script?" or "Make this a
  skill?", what would be different and one example of now and then. **Yes** starts a turn in that chat that writes it.
  **Not this one** is final. Either way the task is settled, and never asked about again. There is no "always".

## A script that breaks

A crash is a mistake of the script. What it was given not being what it takes, a limit, a call Jess refused or a service
that didn't answer aren't, and start nothing.

1. **The call waits.** `scripts_run` doesn't answer yet. Activity says "The script total broke. I'm fixing it".
2. **What is told of it** (`trouble.py`): the error's name when it is one that exists, the library's lines it went
   through, and the shape of the data. A name in the data is said only when the script's own code has it. A text is only
   its form, such as "a text like 99/99/9999". The error's own message is never said.
3. **The fix** (`mending.py`) is one typed answer of the `research` model, in a run of its own that has no tool and
   isn't tainted. Code refuses one that changes anything but the script, the shared modules it stands on and their
   tests, that changes or removes a test, that adds none, or that gives a script a tool, host or key it didn't have.
   Every check runs. The new test must also fail on the script as it was, with the same error: there it is only run, as
   its types may refuse what the fix makes it take. Then the fix is in use (`library.mend`, which no tool has).
4. **From the second try,** a reader looks at the data itself: a tainted run without tools, that answers with the number
   of a part and one of five words. The run that mends gets these alone.
5. **The work goes on:** the script starts again with [its journal](scripts.md#jesss-tools-in-a-script), so each call it
   had made gets its answer without being made. If the mended script asks for something else than the journal has, it is
   stopped, and that try is lost. One that may have reached a service outside `jess.once` is mended but not run again:
   the run is told, and decides.
6. **After 3 tries,** one card (`scripts.stuck`) about what the script does, never its code: **Leave this one out**,
   **Try again**, or **Pause** for a routine. While it is open, and once left out, the same script isn't started on the
   same data. A script that is given nothing has no "this one", so it is left out that time only.
7. **Tried again,** or run on the same data once its card was dismissed, the script goes on from the journal of what it
   had done, kept with the repair (`script_repairs.journal`) until it went to its end.
   - The run that goes on has [the sources and the taint](outside-words.md) of the one that broke.
   - A script that was changed since, and no longer makes the same calls, is stopped once, and the run is told that the
     next start is from the beginning.
   - When it may have reached a service, the card says that trying again could send it again, in place of "Nothing is
     done twice". One that is given nothing goes on this way only after **Try again**, or in the chat that asked:
     otherwise it is new work.
8. **Of a routine, only the part that broke runs again,** in the same run of it (`try_again` in
   `jess/commands/routines/chaining.py`): the parts before and after it did their work, and don't do it twice. A part in
   your words, or one that follows a skill, is told what it did and said before, with what it gave the script. A part
   you answer is a chat, so its card is the chat's, and it goes on there.

**On the routine's page:** the repair keeps which routine it is of and the number of the try, noted as each starts
(`script_repairs.routine` and `tries`), and each change is an event of the [live stream](backend.md#live-updates).
`GET /api/automations` gives the last ten of each routine as `repairs` (`of_routines.py`): `mending`, `mended`, `stuck`,
with its card as `decision_id` while that is open, or `ended` when the run that mended it stopped. One that is mended
raises no card and no notification.

When no model can be asked, as at the spending limit, the sandbox is away, or you [locked the script](scripts.md), the
run gets what the script said as it broke. A sub-run raises no card: the run that started it is told. A script that is a
part of a routine is mended the same way; when it can't be, that part fails, and the parts after it go on.

**A planning rule in your own words** (`rules.py`, the job `scripts.mend_rule`): the plan is refused and
[the current one stays](scheduling.md).

- The rule is mended the same way, asked the same again, and follows its mended script (`rules.follow_mended`). Then the
  plan that waited is made. Its card says **Plan without it**, which turns the rule off, or **Try again**.
- While that card is open, or the rule is being mended, nothing else mends it.
- Afterwards, a rule that breaks is mended again.
- A repair can end before it knew whether its fix does, as at the spending limit or when the sandbox is away: no card
  asks, and the script is then ahead of the rule.
- The next repair starts from there: it asks the rule first, as that fix may do, and only then mends it.

## Looking back

Once for a chat, or for a run outside one that may write scripts and skills, after 30 quiet minutes (the jobs
`runs.once_quiet`, then `runs.look_back`).

- **Only when there is something** (`signs.py`, by code): you corrected it (`skills_corrected`, with or without a skill)
  or undid it, a tool failed and then worked, or it took 10 tool calls. It is looked at when a run ends, and when you
  undo what one did, which is only possible after its end. Otherwise nothing is queued and no model is asked.
- **One typed answer** of the `chat` model, without tools (`lesson.py`): nothing, most of the time, or one change to a
  skill or a script. It reads what was said, the steps, and whole, the skills and scripts used. It can't change one it
  wasn't shown.
- **How it is kept:** a script comes with a test and passes its checks, and reaches no service it didn't. A skill is
  held to [its limits](skills.md#a-skill). It is in use at once, and
  [Activity and its page](scripts.md#what-jess-changed-by-itself) say what is different, with Undo.
- **After someone else's words** in the chat or the run, it is always [a draft](scripts.md#changes-that-wait), whatever
  your settings say.
- **Off:** the setting `looks_back`, on by default (`PATCH /api/settings`): Learn from our work, in Settings, Skills and
  scripts.

**No loop:** repairs, offers and looks back are runs of kind `model`. Only an agent's run is looked back on, only a
chat's turn is compared, and no repair starts a script but the one that broke.

## Tests

| What | Where |
| --- | --- |
| a script mended and gone on with, the orders in its data that never reach the run that mends it, no fix that widens, the card after 3 tries, and going on from there | `tests/test_script_repairs.py` |
| a planning rule mended, its plan, its card, and a repair that was cut short | `tests/test_rule_repairs.py` |
| a part of a routine that breaks, and trying that part again alone | `tests/test_routine_chain.py` |
| the first, second and third time you ask, yes, no | `tests/test_asked_again.py` |
| what is looked back on, once, off, and always a draft after someone else's words | `tests/test_looking_back.py` |
| an email that gives orders at each step, all the way | `tests/test_hostile_email.py` |
| what each of these runs may do | `tests/model_run_rows.py` |

The model's part is measured by the jobs `same-task` and `lessons` of [the benchmark](../guides/model-benchmark.md).
