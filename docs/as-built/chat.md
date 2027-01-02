# Chat

Talking with Jess, in the API: the agent loop, chats and their turns, questions, pasted keys and compaction (tech §1.8,
§1.16, §4.1, §4.5; D94, D96, D98, D99, D102; `jess/agents/`, `jess/chat/`, `jess/api/chats.py`; migrations 0046, 0048,
0054, 0058, 0077, 0101, 0106 and 0118). It works on [runs](runs.md) and [models](models.md). The screens:
[Chats](web-chats.md#chats).

## The agent loop

- **The loop** (`jess/agents/loop.py`): Pydantic AI over Jess's own model and tools. It asks the model, runs the tools
  it calls, and asks again, for 50 requests at most in a run, those after a question included (`too_many_steps`), and
  fewer in [a sub-run](web-research.md#the-researcher). An output that doesn't hold is asked again once, then the run
  ends with `invalid_output`. Every run ends as an answer, a question, or the reason it stopped.
- **Dates, times and amounts** in a text for the screen are markers with a plain value, such as `{{date:2026-12-28}}`,
  `{{time:2026-12-28T16:30}}` and `{{amount:11.40 EUR}}` (`markers.py`). One that can't be read is an output that
  doesn't hold.
- **Prompts** are files with a version in git, `jess/agents/prompts/`.
- **Outside a chat** (`background.py`): a job's agent whose question ends its run (below), and which a limit stops.
- **Traces** (`tracing.py`): sent to the OpenTelemetry collector at `tracing.endpoint`, off unless it is set. What was
  said is left out unless `tracing.include_content` is on.

## Chats and turns

- **The routes** (`/api/chats`): list, open (on items, a setup guide or a page of the [brain](brain.md), with a first
  message or none), read, change its model or guide from the next turn on, delete, write, and take back a message. The
  request log keeps neither their queries nor their bodies (`@unlogged`), nor those of an answer to a card. Each change
  of a chat is an event `chats` of the [live stream](backend.md#live-updates).
- **The tables** (`jess/db/chat_models.py`): `chats` (its title, from the first line you wrote or the Inbox card it was
  opened on, its own model, the setup guide or the page it is on), `messages` (`author`: you, Jess, or
  [another agent](agent-keys.md#talking-to-jess); `own_words`: yours alone, in one Jess wrote around your answer to a
  card), `chat_items`, the items it was opened on, those its turns wrote and those of its Inbox cards, and `chat_cards`,
  [those cards](#about-an-inbox-card).
  - They aren't written by commands: a chat isn't undone, and the words of a deleted one are kept nowhere.
  - What it changed and cost stays.
- **A turn** (`turn.py`, `turns.py`) is a run of kind `agent` and an async task of the API, never a job. A chat has one
  at a time. It goes on when its client leaves. When its process ends, the next start keeps what it had said, marked
  `interrupted`, and answers what was never read.
- **On a page of the brain,** each turn reads it as it is now (`page_now` in `context.py`), given again only once it
  changed. It is read as `brain_read` gives it: a source of the turn, and one with
  [someone else's words](brain.md#in-runs) goes through the [gate](outside-words.md) whole and taints the turn. The chat
  keeps the page's path: one renamed or deleted since is told as gone.
- **Pictures** (`pictures.py`, table `message_pictures`; features §18c): up to four with a message, 5 MB each, JPEG,
  PNG, WebP or GIF (most models read no HEIC), checked by their content, and given back by
  `GET /api/chats/{id}/pictures/{picture_id}`.
  - They are deleted with the chat. One is outside material: the transaction that reads the message taints the turn, at
    its start or while it works, and the chat from then on.
  - The model gets the picture itself; what is kept of the exchange has a mark in its place, put back as the same
    picture in the next turns, the newest first up to 15 MB.
  - When the model refuses a request (`request_refused`), the pictures it had stay marks from then on, so one it can't
    read never blocks the chat.
  - A model that can't see is refused one (409 `no_vision`), and reads the mark when it is picked later.
  - The app offers it in Help me with this alone.
- **Its stream**, `GET /api/runs/{id}/events`: the run's events from the first, or after `Last-Event-ID`, then each new
  one. `tokens` adds to the reply, `restart` gives the text that stands in place of all before it, `read` says which of
  your messages were read, `question` which card waits, and `end` closes the stream.
- **While it replies** (D102), what you write waits. The turn reads it before its next request to the model, or the next
  turn starts with it. Until then it can be removed; after, 409 `already_read`. Stop ends the turn, and what still waits
  starts the next one.
- **What the model reads** (`context.py`): the stable part (the prompt, [how to work with you](agreement.md), your soul
  file, the [index of the scripts](scripts.md#the-tools), that of [the skills](skills.md#in-a-run) and the
  [core facts](brain.md#in-runs), kept with the chat, then the tools), the boundary of the cache, what was said, and
  what is true now: the time, the chat's items, its [Inbox card](#about-an-inbox-card), its page of the brain, your
  scheduling rules, the guide, and the core facts once they aren't those of the stable part, so an edit is read from the
  next turn on.
  - Each of these is given again only when it changed.
  - What was exchanged is kept as `json`, not `jsonb`, which would reorder it and lose the cache.
  - A tool call that never got its result, as when you stop a turn at its question, is given one that says it was
    interrupted.
- **Compaction** (`compaction.py`): once what was said fills half the model's context (the smallest of
  those that may answer), or 300 KB, its start is distilled
  into notes on its items, tasks, facts for [the brain](brain.md#in-runs) and a summary, by the model for summaries, or
  the chat's own when that one fails.
  - All are written in one transaction with its removal from the context.
  - The model is given up to 20 pages the chat read or wrote, so as not to say again what they say; one with someone
    else's words is left out when the turn has read none, since it would taint it.
  - When both fail, or the brain can't be written, the chat goes on whole.
  - The messages you see stay.
- **What it asks and changes** (`changed.py`, `views.py`): a chat gives the approvals its tool calls raised
  (`tool_calls.decision_id`), and those asked again since because their target changed, open and answered, and the tasks
  its replies added, changed or moved, with their planned time before and after, without what you undid.
  - A reply gives the tools it used, with [the code it ran and what that printed](workspaces.md#the-tools), those of the
    runs it started, its cost with theirs, and [the pages of the web](web-research.md#what-you-see) it is from
    (`started.py`), and names its change set until it is undone.
  - It has the address of [the view it opened](views.md#by-asking) (`opens`, `tools_used.py`).
  - In the list, a chat waiting for an approval is `needs_yes`.
- **A no with a reason** to an [effect](effects.md)'s card is written in the chat that asked, as a message of yours, and
  its turn revises what it asked for; [work in the background](#work-in-the-background) that hasn't reported yet is told
  it instead, and goes on with it. When no chat asked, a new one opens with it (`instead.py`). What you want changed in
  a [draft](mail-replies.md#the-draft) is written in the same way, in the chat that wrote it.
- **What is in the way** of a task put off three times: your answer to [that card](replanning.md#what-slipped) opens a
  chat on the task, named after it (`in_the_way.py`). Its first message, written by code, has your answer and the last
  five times that passed, with nothing in `own_words`, and its first turn starts at once.
- **Another agent's chat** (`agents.py`, `chats.agent_key_id`) is one an agent of yours writes in, with its key: a turn
  answers it or you, and reaches [what the key's spaces hold](agent-keys.md#talking-to-jess).
- **Over a limit** (D99) the turn answers, and its reply says which limit (`over_limit`).
- **Others' words** reach it [checked and marked](outside-words.md): titles, tools' answers, and the summary a
  compaction leaves in a chat that read some. When something couldn't be checked, or the brain or
  [the web](web-research.md#searching) couldn't be searched, its reply ends by saying so.
- **A chat that read others' words** stays tainted: its later turns start tainted, with the sources of those before.
- **A part of a routine** you answer is a chat too, with its own block in the stable part and its own tools
  ([routines](routines.md#a-run)).
- **The interview about how you write** is a chat with its own prompt and two tools of its own
  ([how you write](writing.md#the-interview)).

## Work in the background

A turn hands a long piece of work to a run of its own, and ends (features §9b; `work.py`, `work_reports.py`,
`work_waiting.py`, `work_views.py`; table `handed_work`).

- **Handing over** is a tool of chats, `work_hand_over`: a title, all there is to do, as the run doesn't see the
  conversation, and the name of what it makes. A chat has five at once at most. The run's `works_for_id` is the chat;
  `chat_id` stays a turn's own.
- **What it may do** is the tools its turn had that a background run may have too:
  [never more](runs.md#what-no-run-may-do), and none of those only chats get, such as your mail, the weekly review and
  the handing over itself. It has the turn's sources, is tainted if the turn was, and uses the chat's model. It doesn't
  answer a message of yours, so an [effect](effects.md) no rule allows asks. It is about the chat's items, files and
  scripts, and what you wrote there counts as your words.
- **The chat stays free.** You write, close it or delete it, which stops its work. The next turns are told what is under
  way.
- **Where it is:** the text the model writes between two steps. Its first line is what it is at; the rest, a table or a
  list, is what it has so far, shown beside the chat. In the list the chat is `working`, with that line.
- **Its report** is a message of the chat (`background`), written in the transaction that ends the run, so it comes
  once: the text, how long it worked without the time it waited for you, what it did under Show work, and beside the
  chat what it made. The list says `reported_back`. The next turn reads it, and is tainted if the run was. No
  notification is sent.
- **A question** ends its run as [any background question](#questions) does, and is in the chat too. **An approval**
  doesn't stop it: it does the rest, then waits with what it has. Once every card is answered and what you said yes to
  is carried out, a new run is told each answer and goes on, once. An approval raised before a question is still waited
  for after that question's answer. A card you close counts once its 10 seconds of Undo are over, as an answer does. All
  of its runs have one Undo, unless you used it meanwhile.
- **Stop** (`POST /api/chats/{id}/work/{work_id}/stop`) cuts the run's lease, or drops its question, and the chat says
  so. Nothing the run writes afterwards is taken. An approval it already raised stays open.
- **Restarts:** work still queued, or waiting for you, goes on. A run cut at work isn't started again, as it may have
  acted: the worker's next pass writes in the chat that it was cut.
- **At a limit** it stops as background work does, and its message says which limit is used up. While
  [all its models rest](models.md#models-and-costs) it waits, and goes on by itself.
- **An import's runs** are shown the same way ([imports](imports.md#going-through-it)), with where they are. They report
  nothing: a part is a card, and an app that was read is said in a message. Stopping one stops the import, but for one
  whose [app is being read](imports.md#from-a-connected-app), refused here: `import_go` stops that.

## About an Inbox card

Any card of the Inbox can be talked about, and the whole Inbox gone through in one chat (features §9a, D194; `cards.py`,
`cards_told.py`; table `chat_cards`). Code does all of it: no model is called until you write.

- **Opening:** `POST /api/decisions/{id}/chat` gives the first chat the card is in, or a new one named after the card
  and linked to its item, with no message and no turn. A card closed before it had a chat is refused, 409
  `stale_decision`.
- **The card in hand** is the first of the chat's cards still open, given last in the chat's `cards`, with what is
  beside it, after those closed. It is the Inbox's own card, answered by the same command, and what you write doesn't
  drop it, unlike [a question](#questions) a turn asked. The list says `question` while there is one.
- **The next one:** at the end of every change set that wrote a card, `follow_cards` looks at the chats whose cards
  changed. Once none of a chat's cards is open, the Inbox's first card that wasn't in it joins: whether the last was
  answered here, in the Inbox, or closed by itself. The kinds no answer closes come last. What the chat's own turns ask
  or [found to connect](services.md#finding-one), or Jess asks there by itself, is left out: it is in the chat already.
  Undo opens the card again, so it is the one in hand again. A chat that reached the end isn't given the cards raised
  later.
- **What a turn knows:** the card, what is beside it, and what was answered so far, in blocks of `context.py`. It can't
  answer a card or put it away: no run has those commands.
- **Outside words:** a card taints its chat for good unless its kind says whose its words are
  ([`words`](../guides/commands.md#decision-cards)), or when its item holds someone else's. A turn reads such a card
  through the [gate](outside-words.md), once answered too: it is judged by every item it names, as while it was open.

## A task you do together

Its time opens a chat on it, by code alone ([as built](own-tasks.md#a-task-you-do-together); `together.py`). The chat's
`together` says which task, when, and whether it is done; `made` is what was prepared, until work in the chat makes
something else. A message told from a preparation says when that was ready (`prepared_at`); one said with nothing
prepared has no run. The list says until when it goes on (`together_until`).

## Questions

The tool `ask_user` raises a card of kind `runs.choose`, `runs.confirm` or `runs.fill_in`
(`jess/commands/runs/questions.py`).

- **In a chat** the card is in the chat and in the Inbox, and the turn waits for it, holding no transaction. Writing
  something else dismisses the card. If the turn was cut meanwhile, the answer starts a new one, which first goes on
  with [the script that asked](scripts.md#jesss-tools-in-a-script), if one did.
- **In any other run** (`parking.py`) the run keeps its state and ends with `needs_you`, so it holds no worker. Ten
  seconds after your answer, while it can be undone, a new run goes on from that state, once (`runs.resumes_run_id` is
  unique), with the same tools and sources. On a task that [something holds](own-tasks.md#what-holds-it), it goes on
  once nothing does. From then on the answer can't be undone. A run whose models all rest
  [waits in the same way](models.md#models-and-costs), until the first is back.
- **In a script** the program ends at the question, and
  [starts again with your answer](scripts.md#jesss-tools-in-a-script), doing nothing twice.
- **Asked by Jess itself,** without a tool that waits (`BY_ITSELF`): whether to
  [keep how a task is done](learning.md#the-second-time), and what to do with
  [a script it couldn't mend](learning.md#a-script-that-breaks). They are shown in the chat, no turn waits for them, and
  writing something else dismisses them. **Yes**, or **Try again**, starts a turn there (`goes_on_in` in `instead.py`).

## Pasted keys

A [configuration of another assistant](services.md#finding-one) is taken out first, whole, whatever its keys look like.

- Then `jess/parsing/keys.py` finds the others, and `jess/commands/keys.py` has the refusals (D96): a key of a known
  format is taken out of what you write before it is stored, logged or read by a model, and the answer says where it was
  in the text, so that the app can offer to save it.
- A string that only looks random is refused with 409 `might_be_a_key` and nothing is kept; the same text goes with
  `send_anyway`.
- An answer to a card that holds a key is refused (422 `key_in_answer`).

## Tests

`tests/test_chat_cards.py` (a chat about Inbox cards: no model called, the next card, Undo, what a turn knows, the
taint).

- `tests/test_chats.py` (turns, replay, a cut process, compaction, deletion), `tests/test_chat_steering.py` (writing
  during a reply, Stop, questions, keys, outputs that don't hold), `tests/test_chat_pictures.py` (what the model sees,
  the taint, refusals) and `tests/test_background_agents.py` (a question that ends its run, the limit no run can raise,
  traces), on `tests/chat_desk.py`; `tests/test_chat_instead.py` (a no with a reason), `tests/test_handed_work.py` and
  `tests/test_handed_work_security.py` (work in the background, on `tests/work_desk.py`).
