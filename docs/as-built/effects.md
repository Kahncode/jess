# Effects, approvals and trust

What decides whether Jess acts, asks or refuses, and makes each effect once (tech §1.5, §2.4, §2.6; features §9, §9b;
D15, D16, D18, D117 to D121).

- In `jess/commands/effects/`, `jess/tools/effects.py`, `jess_secrets/effects.py` and `shared/effect_contract.py`;
  migrations 0049, 0057, 0065, 0068 and 0073.
- How to add an effect: [the guide](../guides/agent-runs.md#effects).
- The real ones are [your own events](#your-own-events),
  [archiving and labelling emails](#archiving-and-labelling-emails),
  [the automatic reply](#the-automatic-reply),
  [writing a reply and sending an email](mail-replies.md), and
  [using a tool of a connected server](services.md#in-a-run).
- **What an effect declares** (`actions.py`): its action, connection, space, target with its version, recipients, free
  text, whether it reaches someone else and whether it can be undone, all derived by its own code. `for_target` may pick
  another class for what the target says now, as for an event with guests, or one that has none left; it is asked again
  when the target changed after your yes.
- **The decision** (`deciding.py`), inside the one command a run has for it (`effects.request`), in this order:
  1. your no;
  2. your trust rule;
  3. for a tainted run whose effect reaches someone else, whether rules name every recipient;
  4. then the checks of [confidentiality](#confidentiality), on [items and events](#confidentiality),
     [files you added](#files-you-added), [files in Drive](#files-in-drive), [pages of the brain](#pages-of-the-brain)
     and the [core facts](#the-core-facts), [of the recipients](#is-it-really-them) and of
     [your time off](time-off.md#what-waits-while-you-are-off), which can only turn it into a card;
  5. last, for what would reach someone else without one, the [safety checker](#the-safety-checker).
  - With no rule, a run that answers a message of yours (the name a [routine's part](routines.md#a-run) opens its chat
    with isn't one) does at once what touches only you and can be undone.
  - Everything else asks.
  - The run, its taint and the message it answers are read from the database.
- **Trust rules** (`trust.py`, `trust_rules`): an action of a connection in a space, for everyone or one recipient:
  `ask`, `tell` or `silent`. A recipient's own rule comes first; with several recipients the strictest decides, and all
  must be covered. A constraint holds the ceilings: money, and
  [sharing or deleting a file in Drive](drive.md#changing-files), `ask`; deleting anything else, `tell`. They go with
  their account or space. The open cards of a removed space are closed too, which is no answer of yours: Jess may ask
  again in the space its things moved to.
- **The card** (`cards.py`; what its answers write is in `approving.py`) is written from the effect.
  - `tick` is what "Don't ask again" allows, in its exact words; it isn't offered for money, for a file shared or
    deleted, beside a warning, large or not, when it is too long to show whole, or for an effect that always asks
    (`Declared.asks`), as an [email that asks again](mail-follow-ups.md#asking-again) does.
  - Ticked (`dont_ask_again`), the yes writes a `tell` rule for each recipient, or for the space, in the same change
    set.
  - `beside` (kind `effect`) has the effect's name in code (`action`), the message it comes from, and its chat; the text
    of a [message it sends](mail-replies.md#its-card), or the long arguments of a [server's tool](services.md#in-a-run),
    is in the payload (`quoted`), the whole message and the email it answers `beside`, as are, for a
    [meeting agreed by email](mail-sorting.md#agreed-meetings), the email that settled it and what was checked; the
    answer's `held_s` says how long Undo has.
- **A yes** makes a grant (`approval_grants`) for this exact effect and its target's version, good for an hour, and a
  job. What reaches others waits 10 seconds first; Undo removes the grant, the rule and the job's effect, and opens the
  card again. The job reads the target again: when it changed, or the yes is too old, nothing is done and a new card
  says what changed; when it can't be read, the effect ends `failed`.
- **A no** is kept in `declines` for that action on that target (or on its `matter`, when one target may be several
  questions), and so is a card dismissed or left to expire, from its expiry on, even before the job marks it. Only a run
  answering a message written after it may go on with the pair.
  - **A no with a `reason`** isn't kept: it is written in the chat that asked, or in a new one when no chat did, whose
    turn revises it (`jess/chat/instead.py`). [Work a chat handed over](chat.md#work-in-the-background) that hasn't
    reported yet is told it itself, and so is Jess's [work on a task](own-tasks.md).
- **The journal** (`journal.py`, `effects`): a line committed before the effect is made, with its idempotency key, the
  run and its fence token, why it was allowed: `message`, `rule` or `approval`, and what the checks said of it
  (`reasons`): the warnings and the safety checker's doubt you said yes to, or that it agreed.
  - It ends `done`, `failed` (known not to be made), `uncertain` or `asked_again`.
  - Activity's entries carry it as `effect`, and `why`, what allowed the entry (`jess/commands/activity_why.py`), for
    those that are no effect too.
  - The same action with the same arguments on the same target isn't made while another is under way or uncertain, nor
    again by a run whose last effect there it was, whatever the target's version, which the effect itself changes.
- **Uncertain** (`uncertain.py`): cut short once a write may have left. What the API or the worker left running is
  marked so when that process starts again, and a card asks what you find, in the effect's words, and has beside it
  (kind `uncertain`) when it began, what you approved and the page to check. It is never tried again. What only waited
  is queued again. An effect whose service can tell (`can_look`, as an email in Sent) is looked for there first
  (`looking.py`): found, it is done and nothing is asked.
- **The card follows its target** (`reshowing.py`): a draft edited in Gmail is shown as it is now, with the checks done
  again, before you answer.
- **`secrets`** checks each write of an effect again, with the same rule matching: a grant for this action, target,
  version and digest, unexpired and never used, or a rule that covers it, or D119's own case for a request with a run's
  lease.
  - A grant may be for several uses of a server's tool (`uses`, 500 at most), as when
    [an app is cleaned up](imports.md#cleaning-up-there): each goes out once.
  - `jess` passes the grant and all the rules on just before the effect, never for a run. It answers 403
    `effect_not_allowed` otherwise.
  - It takes `jess`'s word for what the request does, and that a request is an effect at all, except for a write to a
    Google calendar, a change to where emails are, an email that is sent, the automatic reply, a change to a file in
    Drive and a call of a server's tool, whose content it compares with what was allowed
    ([your own events](#your-own-events), [your emails](#archiving-and-labelling-emails),
    [the automatic reply](#the-automatic-reply), [Drive](drive.md#what-the-vault-lets-through),
    [servers](services.md#requests)).
- **Jess's own actions** (`OWN_ACTIONS`): what it may [add without asking](captures.md#adding-without-asking), under the
  connection `jess`, and the [kinds of work it may take](work-offers.md#learning), each in its own space (`space_id` of
  the list). They are no effects, but have their rules in the same table and list.
- **The tools of connected servers** (`tool_actions.py`) share two effects, `mcp.call` and `mcp.call_deletes`, which the
  list leaves out (`Effect.listed`). Rules, grants and noes name each tool by an action of its own
  (`Effect.rule_action`), under its server's connection, and the list has those you accepted that act.
- **The API:** `GET /api/trust` lists each connection's actions with their ceiling and rules; `PUT /api/trust/rules`
  adds or changes one (409 `above_ceiling`), and `DELETE /api/trust/rules/{id}` removes it.
- **Not yet:** a notification for what is "told": it is in Activity, and in the answer of the chat that did it, and is
  none of the [five kinds that notify](notifications.md). A routine's or background run doesn't go on by itself after
  your yes: the effect alone is made. [Work a chat handed over](chat.md#work-in-the-background) and Jess's
  [work on a task](own-tasks.md) do. The passkey for spending comes with its own work. Settings' page is
  [What I can do alone](web-settings.md#what-i-can-do-alone).
- **Tests:**
  - `tests/test_effect_decisions.py` (every combination)
  - `tests/test_effects.py`
  - `tests/test_effect_cards.py`
  - `tests/test_effect_invariants.py`
  - [the invariants](runs.md#what-no-run-may-do)
  - `tests/test_malicious_material.py`
  - `tests/test_secrets_effects.py`
  - `tests/test_trust.py`
  - `tests/test_chat_instead.py`
  - `tests/test_confidentiality.py`
  - `tests/test_two_clients.py` (a reply, a follow-up, an invitation and a new email with another client's notes, thread
    or document, and with their own)
  - `tests/test_brain_confidentiality.py`
  - `tests/test_safety_checker.py`
  - `tests/test_recipients.py`
  - `tests/test_domains.py`
  - `tests/test_brain_security.py`, which has the brain's security rules in one place.

## Confidentiality

`confidentiality.py` (features §18, tech §1.5), in code alone. It reads an effect that carries free text a run wrote
(`Declared.text`) and reaches someone else: the title, place and description of an event made with guests, the new ones
of an event that has some, [an email](mail-replies.md#confidentiality), the text of a
[file in Drive](drive.md#changing-files) that others see, or the arguments of a [server's tool](services.md#in-a-run). A
change of times or of [guests](#guests), or one that only empties a field, has no text, so it isn't checked.

- **What the run had read** is its `run_sources`, which hold those of its chat's earlier turns, and of the run an answer
  of yours resumed.
- **What may go:** the event itself, with the other dates of its series, and what is in the same project or in one
  inside it. Nothing links an event to a project yet, so it is in each project whose whole title its own title names
  ("Contoso: kick-off"), when you wrote that title: not someone else, nor a run (`titled_by_you`, by the journal of
  effects). The same goes for another event the run read.
- **In no project,** a thing is another matter, unless a message this run answers has its whole title.
- **What a connected server answered** is a warning in a text for anything but that server, unless a message this run
  answers names it.
- **Anything else** is a warning that names up to four sources, or three and how many more, by project, by space when it
  is in another one, or by title, and the project or the addresses it goes to. What was removed since is a warning too.
  The card then shows whatever your rules say, with no tick.
- **Asked again** after its target changed, an effect is checked again: an event may have guests since.
- It says what the run had read, not what the text repeats, so a run that looked through a whole week is warned about
  it.

### Files you added

`file_sources.py`.

- A [file](sources.md#going-through-it) goes by topic: a passage the run had read goes without a warning when its
  project is one the text is for, or inside one, or when everyone it goes to is the person it is about or works with
  them, at an address you confirmed.
- A passage of no topic, or of two, and a file read as a whole go to nobody else without one, unless a message of yours
  that the run answers names the file.
- A thread's passage may also go to those who are in the thread.
- The [notes of a meeting](after-meetings.md) go as a file does; those only linked count as read whole when
  `read_source` gives them.
- The projects of a thread are those of the items it led to, by the sorting of its emails or by going through it.

### Files in Drive

`jess/commands/drive/sharing.py`. Nothing says whose matter a [file in Drive](drive.md#finding-and-reading) is, so any
the run had found or read is a warning, which counts them and names none. The file the effect changes isn't counted:
those who see it have it already. Your message naming a file doesn't lift it.

### Pages of the brain

`page_sources.py`. Each [page](brain.md#in-runs) a search or a read gave the run, but the core facts.

- **Who a recipient is** is told by the email addresses you confirmed or [wrote to](people.md#those-you-wrote-to) alone.
  Any other, claimed ones included, matches no one, so no page may go there. An address several people share must fit
  them all.
- **A page may go** to the person or company it is about, to people of the same company, and to those of its projects:
  whom a project's page links to, and whose own page links to it. A project's page may also go where the event's title,
  in your words, names it.
- **What a page is about:** a person's or a company's is about them alone, whoever else it names. A note is about all
  the people and companies it links to: outside its projects, it goes only to someone all of them are with. One that
  links to nobody and no project is a warning for anyone.
- **A link counts** only on a page no tainted run ever wrote in, since someone else's words may have put it there. When
  the brain can't be read, nobody is known to be in a project; the links a page had when the run read it still count.
- **The warning** names the pages, and the recipients they aren't for: by company, by person when they have none, or by
  address. Your message naming the page doesn't lift it.

### The core facts

`core_sharing.py` (D139), in `effects.request` too. Having read them is no cause for a warning; the text is compared
with them, whether or not a card asks anyway.

- **How:** the command begins nothing and gives back the `comparison`, among the `questions` of `checking.py`;
  `doing.py` asks the `classifier` role outside any transaction, by the prompt `give-away.md`, and requests again with
  what it said. It is sent your messages the run answers, the facts by number and the text, marked as someone else's
  words. With nothing on the page, no model is asked.
- **What it says** is numbers of facts, never words. Code writes the warning from the page, and drops a number that is
  no fact's.
- **A card with a reason in code's words** comes of a failure, a spending limit, no answer in 20 seconds, an invalid
  answer (asked again once), numbers of which none is a fact's, a page that can't be read, and an answer on another
  text, page or message than the ones that stand now.
- **It can only add a warning:** nothing else reads the answer, and the rules, the other checks and the safety checker
  decide as if it wasn't there.
- **Asked again** after its target changed, the text is compared again.

## Is it really them

`recipients/` (D133, D146, D151; features §18, tech §1.5, §4.4), on every effect with recipients, whether or not a card
is shown. That is an event with guests, or an email. Your own addresses are left out.

- **An address is known** when you confirmed it or wrote to it, as in [people](people.md#known-or-claimed). Whom it is
  for comes from the name the effect gives, for a guest already invited the one Google has, or from whoever it is
  claimed to be of. The name may be a company's, whole: its own addresses are then the usual ones, and those of the
  people there are known for it too. A name may be anyone's words: it only says whom to compare with.
- **A large warning,** of a known address too: the person named has others and it isn't one, nor one of their company's
  (`other_address`); the message answered asks for answers at another registrable domain than its sender's
  (`reply_elsewhere`).
- **A large warning, of an address that isn't known:** it is [nearly the same](people.md#those-you-wrote-to) as a known
  one, or its domain is (`looks_like`); a free mailbox where you know the company's domain (`free_mailbox`, listed in
  `domains.py`); two alphabets in one part of the domain (`mixed_scripts`); no mail server (`no_mail`); a domain of 30
  days or less (`new_domain`); a name or a company a model says doesn't fit (`wrong_name`, `wrong_company`).
- **A plain line** under the address: you never wrote to it, and what couldn't be checked. It follows your rules, and
  the tick is offered.
- **What is asked outside** (`asking.py`), for addresses that aren't known alone, and outside any transaction: the
  command gives back the `questions` of `checking.py`, with those on the core facts, and `doing.py` requests again with
  the answers. An answer to other questions than those that stand now counts for nothing, and one can only add to what
  was found.
- **Domains** are asked of `secrets` (`jess_secrets/domains.py`), which gets a domain and no more: mail servers from DNS
  over HTTPS, the date from the registry IANA names. It asks only for the registrable part, by the public suffix list in
  `shared/`, so whether a name under it gets mail is never known. Each lookup has 5 seconds, and an answer is remembered
  for a day. Some endings, such as `.de`, have no registry that answers: the age couldn't be checked.
- **The model** (`fits.md`, the `classifier` role) gets the name, the company, its domain and the address, marked as
  someone else's words, for up to 20 addresses, in 20 seconds. With neither a name nor a company, it isn't asked.
- **The card** (`saying.py`) has `large_warning`: what is wrong, the two addresses with what `differs` in them, and why.
  When the address looks like a known one of someone else, it is compared with the usual address of whom it is for, and
  the reason names the one it looks like. With several, up to three others are in the small warning, and the rest are
  counted. Its yes says "anyway". `usual_label` is there when the effect can go to the address you know
  (`Effect.readdressed`), never for guests: an invitation keeps the addresses it was asked with.
- **"Send to the usual address"** (`to_usual` in the answer) makes a grant for that other action. Before it is made,
  everything is checked again, and what its first card didn't say is asked on a new one.
- **Kept** as `recipient_findings` with the effect, by a rule too, and with your yes.
- **Beside the card:** what was checked, and where the address and the usual one come from (`beside.py`).

## The safety checker

`checker.py` (D121, tech §4.4): one typed answer of the `classifier` role, by the prompt `check.md`, with reasoning off,
200 tokens and 20 seconds at most.

- **When:** only once all else would let the effect begin, and only if it reaches someone else. `effects.request` then
  begins nothing and gives back the question; `doing.py` asks it outside any transaction and requests again with the
  opinion. Each request decides everything anew.
- **What it is sent** is written by code: your messages the run answers, the rule, the action's name, space and
  addresses, and the values each effect gives in `for_checker`.
  - An address that isn't of the usual form, which may hold a sentence, is only said to be there.
  - A text the run wrote is only said to be there, and an event's title is given only when you wrote it, neither someone
    else nor a run (`your_words.py`).
  - Of a message Jess wrote around your answer to a card, only what you typed is given (`messages.own_words`): the
    reason of a no, or the value you filled in.
  - A choice is only said to be there, as a run wrote its words.
- **What it says** becomes an `Opinion`: a doubt or none. Only a yes with a probability of 0.9 or more is none. A no, a
  lower one, an empty or invalid answer (asked again once), a failure, a spending limit or no answer in time are a card,
  with a reason in code's words. So is an opinion on another question than the one that stands now, as when you wrote
  again meanwhile.
- **It can't approve:** an opinion is read only where the decision says "act", and can only make it ask.

## Your own events

What Jess does to events you own (features §9, tech §5.1, D119; migration 0055; `jess/commands/own_events/`): create,
move, change (title, description, place, and times with them), cancel, and [invite or remove guests](#guests), by the
tools `event_create`, `event_move`, `event_change` and `event_cancel` (`jess/tools/own_events.py`), `event_invite` and
`event_remove_guests` (`jess/tools/event_guests.py`), which every run but a sub-run has.

- **Two actions for each:** without guests (`calendar.move`), only you are concerned, and it can be undone. With guests
  (`calendar.move_with_guests`), Google emails them, so it reaches others and can't. Google's own guest list decides
  which, when it is asked and again before it is made. A rule for the first never covers the second.
- **The card** has the event, from, to, what changes, for a repeating event which part, and how many guests Google
  emails, with as many of their addresses as fit in its 12 lines, then how many more there are. When Jess asks again,
  what changed comes first, in lines of its own (up to 8, beside the action's 12), so it never hides the guests. A title
  is shown in quotes, as plain text on one line.
- **What can't be changed**, and says why: an event someone else organizes, one in a calendar you don't own, a block of
  Jess's, one whose guest list Google hides, and one that holds more than an undo could put back.
- **A repeating event:** `this_date` or `whole_series` must be said (`say_which`). One date changes alone. A whole
  series changes its time of day and its length only (`other_day`), counted from its first date on the clocks of its own
  time zone.
- **What is sent** holds only the changed fields, with the version read in `If-Match`. A write without an answer isn't
  made again: the event is read, and when that doesn't tell, the effect is `uncertain`.
- **What `secrets` checks itself** (`jess_secrets/google/own_events.py`): the calendar is yours, you organize the event,
  it isn't marked as Jess's, its guests are those the claim names, `sendUpdates` is `all` with guests and `none`
  without, and every value written is the one your yes or the run's claim has. A guest list is let out only for the
  three actions of [Guests](#guests).
- **Undo:** a change to an event without guests leaves a row in `event_changes`, in the turn's change set, and a note in
  `calendar_writes`, so the turn's one Undo puts the event back ([undo](calendars.md#writing-in-the-calendars)). Your
  undo makes a grant of its own, for `calendar.put_back` (`calendars/putting_back.py`). A change guests were emailed
  about is recorded in a change set apart, which has no undo.
- **The calendar's copy** follows at its next sync, asked for at once.
- **Tests:** `tests/test_own_events.py` and `tests/test_own_event_guests.py` (from the tool to the fake Google and
  back), `tests/test_own_events_outside.py` (what a run wrote after reading someone else),
  `tests/test_own_event_writes.py` and `tests/test_guest_writes.py` (what `secrets` refuses).

### Time off

The tool `time_off_add` (features §7b, D119, D206; `jess/tools/time_off.py`, `jess/commands/time_off/adding.py`) takes
whole days off in one or more spaces, each with an event of its own. The action is `calendar.create_time_off`, an event
of yours without guests.

- **Which event:** on the main calendar of an account of the space, an out of office when that account is for work. It
  is at times, from midnight to midnight where you are, and always says `declineNone`: Google declines nobody for it. An
  account of the kind personal, a space with no account of its own, which uses another's main calendar, or an account
  where Google refuses the kind, gets an ordinary event on whole days.
- **Only a refusal leads to the ordinary event.** After no answer, the event is read as for any other, and nothing else
  is tried. When a card asked first, a refusal fails the effect and says so: your yes was for an out of office.
- **Each space is asked about by itself,** also when several share a calendar: the card and a no are for the event's
  start and the space (`Declared.matter`). A space you declined doesn't hold back the others.
- **What is fine meanwhile,** in your words, is kept in `time_off`, never in the event. After the next sync, a card asks
  for the [rules](time-off.md#what-is-still-fine) made of it.
- **What `secrets` checks itself:** an out of office goes out only as this action, on `primary`, for a new event, at
  times, with no guest and with `declineNone`. Any other value, or an ordinary event under this action that isn't on
  whole days, is refused.
- **Undo:** `time_off.record` writes the event's row and the time off in the turn's change set, so the turn's one Undo
  deletes the event and ends the time off.
- **Tests:** `tests/test_time_off_asked.py` (from the tool to the fake Google and back) and
  `tests/test_own_event_writes.py` (what `secrets` refuses).

### Guests

`inviting.py` (features §14, D39): three effects that always reach others and can't be undone, 20 people at most at
once.

- **The actions:** `calendar.create_with_guests`, `calendar.add_guests` and `calendar.remove_guests`, each with its own
  permission. A whole series changes its guests at once, or one date alone.
- **Whom it reaches** is everyone Google emails: those added or removed, and those on the list already. So "Don't ask
  again" names them all, and a rule for one guest never covers an event with another beside them. The
  [check of who it goes to](#is-it-really-them) reads the same people.
- **What `secrets` compares:** Google takes a guest list whole, so the claim says who is added and who is removed, and
  `secrets` compares the list to be written with the one Google has. Anyone else added, missing or changed is refused,
  as is a write that doesn't ask Google to email them. The guests who stay keep their answer.
- **An event made with guests** holds exactly the people of the claim. An
  [agreed meeting](mail-sorting.md#agreed-meetings) is asked this way.

## Archiving and labelling emails

What Jess does to where your emails are (features §14, D141, D144; migration 0065; `jess/commands/mail/organizing.py`,
`organizing_effects.py` and `moves.py`): `mail.archive` takes them out of the inbox, `mail.label` puts one label of
yours on them. No tool offers them to a run: code calls `organize`.

- **One effect, one request, one card** for up to 100 emails of an account. The card shows how many there are, the
  account, the label, and the sender and subject of the first 8, then how many more. A no is to those emails and that
  change: a no to one label isn't a no to another.
- **Only where you allowed it:** with labelling and archiving off for the account, or not granted by Google, nothing is
  offered. It is checked again just before the effect, so a yes given earlier does nothing once it is off.
- **What is left out:** an email that is archived, has the label, is in Spam or the trash, or is gone. With none left,
  nothing is asked. They are looked at again just before the change, so one you moved in the meantime is passed over, as
  is, for archiving, one you said [matters](mail-sorting.md#archiving-and-labelling).
- **Your labels only:** `own_labels` gives neither Gmail's own nor Jess's three.
- **What `secrets` checks itself** (`jess_secrets/google/mail.py`): the request is Gmail's `messages/batchModify`, the
  sign-in has the permission, and the label added and the one removed are those the claim names in `mail`, which the
  grant must have too. The emails are those it names, or fewer, never another. Archiving removes the inbox and nothing
  else. Labelling adds one label a person made and nothing else. No request puts an email in the trash or in Spam.
  `secrets` doesn't know which labels are Jess's: `jess` leaves those out.
- **Undo:** the emails really moved are kept in `mail_moves` by the command `mail.record_move`, in a change set of its
  own, whatever becomes of the run. Undo in Activity puts back those still as Jess left them, by a grant of its own for
  `mail.put_back`, the exact reverse. When Gmail can't be reached, it answers 409 `mail_not_put_back` and nothing is
  undone.
- **Tests:** `tests/test_mail_organizing.py` (from the card to the fake Gmail and back) and
  `tests/test_google_mail_moves.py` (what `secrets` refuses).

## The automatic reply

Gmail's own automatic reply while you are away (features §7b, D207; migration 0140; `jess/commands/auto_reply/`,
`jess/tools/auto_reply.py`). Gmail sends it: Jess only asks, then sets it.

- **Always a card:** `mail.auto_reply` turns it on and `mail.auto_reply_off` turns it off. Both have the ceiling "ask",
  so no rule can be given, and no card offers to stop asking. The card has the account, the dates, who gets it, the
  whole text and what is in Gmail now. No answer is a no.
- **In a chat only:** the tools `mail_auto_reply` and `mail_auto_reply_off`. After `time_off_add`, the answer names the
  space's accounts, so Jess offers a reply in one line. Whole days, where you are: it stops at the midnight after the
  last one, shown as 23:59.
- **The text** is written by the `drafting` role in your language and the way you write, for that account
  (`writing.py`). A change to it goes through the same tool, with a new card.
- **Who gets it:** everyone who writes, your contacts alone, or your organization alone for a work account.
- **One you set in Gmail** is read before the card and again before the change: another one by then asks again.
- **Without the permission,** or with the switch off, the tool still writes the text, and gives it with Gmail's page
  for you to turn it on there. To turn one off, it gives the page alone.
- **What `secrets` checks itself** (`jess_secrets/google/auto_reply.py`): a grant, never a rule, for exactly this reply,
  and that turning it on writes plain text, turning it off leaves it off.
- **Undo:** each change is a row of `auto_replies`, in a change set of its own (`auto_reply.record`). Undo in Activity
  puts back the whole reply that was there, by a grant of its own for `mail.auto_reply_back`. One you changed in Gmail
  since refuses it (`changed_since`); a mailbox that can't be changed answers 409 `auto_reply_not_put_back`.
- **When the time off changes** (`following.py`): a reply is tied to the space's time off that shares its days. When
  that one moves, ends early or is gone, the run `auto_reply.follow_run` raises a card.
  - Either may come first. The tie is a row of `auto_reply_ties`, apart from the reply, so a later tie never keeps the
    reply from being undone.
  - It asks to change the dates, with the text written again, or to turn it off when the time off is over or gone.
  - What you wrote in Gmail since is what gets changed, its formatting left out, and the card shows it with its subject.
  - Nothing changes before your yes. Each new time is asked about once, and a card that no longer fits closes.
  - When no model can write the text again, the card has the text as it was, and says to look at its dates.
  - With the permission gone or the switch off, no card can come: the run fails, and says to look at the reply in Gmail.
  - When the mailbox doesn't answer, it looks again in an hour. A reply you turned off in Gmail is left alone, and so is
    one Jess never set.
- **Tests:** `tests/test_auto_reply.py` (from the chat to the fake Gmail and back, and the time off that moves) and
  `tests/test_google_auto_reply.py` (what `secrets` refuses).
