# Mail

Reading a connected account's mail and writing drafts in it, with only what you allowed (tech §5.1, features §14, D141,
D142, D207; migrations 0060 and 0139), in the API and on [its screens](web-connections.md#mail-of-an-account). What it
writes and sends: [Writing and sending emails](mail-replies.md). What Jess makes of each email:
[Sorting new mail](mail-sorting.md).

## What you allow

- **Per account:** `connections.mail`, `mail_send`, `mail_organize` and `mail_auto_reply`, all off at first, changed by
  `PUT /api/connections/{id}/mail` (the command `connections.choose_mail`). With mail on, reading, Jess's labels and
  drafts always come; sending, labelling with archiving, and automatic replies are each a choice of their own, refused
  without mail.
- **What Google is asked** is what is on (`MailChoice.permissions()` in
  [`shared/sign_in_contract.py`](../../shared/sign_in_contract.py), as Google's scopes in
  [`permissions.py`](../../jess_secrets/google/permissions.py)):

  | On | Scopes, beside those of the calendars and contacts |
  | --- | --- |
  | mail | `gmail.readonly`, `gmail.labels`, `gmail.drafts` |
  | sending | `gmail.send` |
  | labelling and archiving | `gmail.messages.modify` |
  | automatic replies | `gmail.settings.basic`: Google has no narrower one that changes them |

- **Turned on later:** the next sign-in asks for what is missing alone, and Google adds it to the rest
  (`include_granted_scopes`). Google adds all that was ever granted to the project, not only the last sign-in's, so
  `secrets` keeps what each connection was ever granted, and asks for all that is on, without adding, as soon as some of
  it is off. A sign-in that still comes back with more, as after an account was removed and connected again, isn't kept
  (`more_than_on`), and the next one asks for all that is on.
- **Asked and granted:** a connection's `missing` lists what is on and wasn't granted. A permission of the mail left out
  never breaks the connection: the calendars work without it.
- **Turned off,** mail is no longer read at once, whatever the sign-in still allows: turning it off waits for a read
  under way, so nothing is kept after it. What was found stays; turned on again, the mailbox starts as a new one, and
  how far back to look for people is asked again.
- **Any choice, on or off,** marks the feature `feature:mail` of the [onboarding](backend.md#onboarding) as met, unless
  it has a mark already, so the Inbox card that suggests mail isn't raised after it.
- **The setup's test** (`POST /api/connections/{id}/test`) reads the mailbox, writes a draft and removes it, and finds
  or makes the labels. The one after each sign-in writes no draft. Both wait for a read under way before they write
  anything of the account, as each writes the same rows.

## What the broker lets out

[`jess_secrets/google/mail.py`](../../jess_secrets/google/mail.py) lists every request to Gmail. Gmail's host is allowed
only for a sign-in with mail.

- **Reads:** the mailbox's place in its history, the history, a search, a thread, an email, an attachment, the labels
  and a draft. The parameter that includes Spam and the trash is in none, and emails are listed by a label of yours at
  most, never by one of Gmail's.
- **Writes:** a label with one of Jess's three names, a new draft, a change or deletion of a draft that names its
  version, and a change to where emails are. A body is written again from what was checked.
- **Where emails are** changes only through `messages/batchModify`, with the permission to label and archive, and only
  by the very change your yes or your rule allowed, to its emails or fewer: out of the inbox, one label of yours on, or
  the exact reverse for an undo ([effects](effects.md#archiving-and-labelling-emails)).
- **Sending** is `messages/send` alone, with the permission to send, and only the very email your yes or your rules
  allow: `secrets` reads it again and compares its draft, recipients, subject, text, HTML form and files
  ([how](mail-replies.md#sending)). `drafts/send` is always refused (`effect_not_allowed`), whatever the token allows.
- **The automatic reply** is `settings/vacation` alone, with its permission
  ([`auto_reply.py`](../../jess_secrets/google/auto_reply.py)). It is read, and changed only to the very reply of your
  yes or your undo: its text, its dates and who gets it. No trust rule is enough
  ([effects](effects.md#the-automatic-reply)).
- **Everything else is refused**, so no email is deleted or moved to the trash or to Spam, and none of Gmail's other
  settings, such as filters and forwarding, is read or changed.

**The send probe** ([`send_probe.py`](../../jess_secrets/google/send_probe.py)) says whether an account's token could
send.

- It is `yes` at once when Google granted a permission that sends, asked for or not. Otherwise it calls Gmail's two ways
  to send with nothing in them, so nothing can leave.
- A refusal for lack of permission to both is `no`; Google complaining of the empty request is `yes`; any other answer
  is `not_verified`. It runs once an account is connected, with each test, and for
  [`jess doctor --security`](self-check.md#jess-doctor---security), through `python -m jess send-probe`.
- The self-check also tries the rules above with requests a compromised `jess` could make
  ([`mail_probe.py`](../../jess_secrets/google/mail_probe.py), `python -m jess secrets mail-rules`): nothing reaches
  Google.

## Reading

- **The interface** is [`jess/providers/mail.py`](../../jess/providers/mail.py), its Gmail adapter
  `jess/providers/google/mail.py`, with `messages.py`, `mail_text.py` and `drafts.py` beside it.
- **New mail** is looked for every 90 seconds in a job per account, `mail.read`
  ([`jess/commands/mail/polling.py`](../../jess/commands/mail/polling.py)), from the history id where the last complete
  read ended. That id moves only once everything up to it is kept, and an email is one row by its id: what arrived while
  Jess was down is found once. When Google no longer knows the id, the emails are listed by date from a day before the
  last complete read. A new mailbox starts with the last 14 days. One read keeps some 200 emails, and the next goes on
  at once.
- **A failure** is the mailbox's own problem, in `mail.problem` of the connection, and each one in a row waits longer.
- **Spam and the trash** are never read. Gmail gives them to whoever asks by id, so each email is first asked for its
  labels alone, and nothing more of one that is there. One you take out of them is found as new.
- **The change marker** `MAIL_CHANGES` ([`markers.py`](../../jess/commands/mail/markers.py)) is every mailbox's history
  id, for the routines that read mail. The sorting has its own marker, which says whether an email waits.

## What is kept

An address header nested too deep to be read names nobody: the email is kept without it, and those beside it are found.

`emails` holds an email's ids, people, subject and date, whether you sent it, whether it is automatic (a list's, a
machine's, or the answer of someone away, by its headers), whether its subject may hold someone else's words, and, for
one of yours, whether it [asks for something](mail-follow-ups.md#what-is-followed).

- Never its text, nor an attachment or its name: they are read when needed and go to no table and no log.
- `mailboxes`, `mail_labels` and `mail_drafts` hold the reading's place, the ids of the labels, and of each draft its
  ids, its version and, until it left, [its text](mail-replies.md#kept).
- No command writes them, so Activity and undo leave them alone. They go with the account when you remove it.
- [Who you wrote to, and when](people.md#those-you-wrote-to), is taken from the same headers, and stays.

## Whose words

An email is someone else's words ([Other people's words](outside-words.md)), except one with Gmail's own mark that you
sent it: the address in `From` proves nothing. Even then, its text comes in two passages, yours and what it quotes.
Everything from the first mark of a quote on counts as quoted, so what you write between the lines or below a quote is
taken for someone else's, never the other way round. The subject of an answer is someone else's too.

## Labels

"Jess", "Jess: manage" and "Jess: follow" are made at connection, or found by their names, and their ids kept: one you
rename is still found. A thread that is read says which it has. "Jess" has the thread
[gone through](sources.md#going-through-it): the mailbox's history says which threads were given it. The other two
[follow the thread](mail-follow-ups.md): each read that finds the mailbox changed lists the emails that have them, and
keeps those Jess never read, however old.

## Drafts

[`jess/commands/mail/drafts.py`](../../jess/commands/mail/drafts.py) writes, reads, changes and deletes a draft of
Jess's. Its version is the id of the message Gmail keeps in it, which each change replaces. A change or deletion names
the version Jess wrote last; Gmail has no such check, so `secrets` reads the draft again just before and refuses when it
is another: `DraftChangedError`, and your text stays. An edit made in the moment between the two requests can't be seen.
To go on from your edit, read the draft and pass its version as `seen`.

## Archiving and labelling

[`organizing.py`](../../jess/commands/mail/organizing.py) archives emails and puts your own labels on them, up to 100 at
once on one card, only where you turned it on. Those already archived, labelled, gone, in Spam or in the trash are left
out. What was moved is kept in `mail_moves`, so Undo in Activity puts back those still as Jess left them. The rest is in
[effects](effects.md#archiving-and-labelling-emails).

## Limits

An attachment is read up to 7 MB, an email's text up to 200,000 characters. What Jess writes in a draft is plain text,
with [files](mail-replies.md#the-draft) when you name some.

## Tests

`tests/mail_contract.py` holds what any adapter must do, on the recorded answers of `tests/recordings/google/mail/`.
`tests/test_google_mail_broker.py` holds the broker's refusals, the scopes and the probe; `tests/test_mail_reading.py`,
`tests/test_mail_choice.py` and `tests/test_mail_drafts.py` go through the API and `secrets` to the fake Google's
mailbox.
