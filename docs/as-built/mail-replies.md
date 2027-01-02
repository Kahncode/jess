# Writing and sending emails

A reply ready when someone expects one, in Gmail and on its card, sent only as you allow (features §14, §18; tech §1.5,
§5.1; D120, D142, D145; migration 0073; `jess/commands/mail_replies/`, `jess/tools/mail.py`, `jess/api/mail.py`), in the
API and [the Inbox](web-today.md#mail-in-the-inbox). An email nobody answered is [asked again](mail-follow-ups.md). What
the mailbox lets Jess do: [Mail](mail.md).

## Whether Jess writes

`replies.py`, the effect `mail.write_reply`, on the [trust ladder](effects.md).

- **Asked once for each thread:** a new email [sorted](mail-sorting.md) as waiting for an answer raises a card, up to 10
  at once, and none for an email older than 3 days. A yes holds for the thread's later emails, and a no until you bring
  the thread up. "Don't ask again" allows it for the space, and the label "Jess: manage" for the thread
  ([following up](mail-follow-ups.md#a-managed-thread)).
- **A yes begins a run** (`reply_run.py`, kind `model`): tainted, no tools, one typed answer.
- **In a chat,** `mail_write` writes at once, as you asked. With `mail_find` and `message_hand_off`, it is given to
  chats alone.

## The draft

- **Whom it goes to** (`wanted.py`) is found by code: whoever the email asks answers for. Everyone is answered when you
  say so, or when the email was addressed to several and the model says the answer is for all of them. In a chat you can
  name To, Cc, Bcc, a subject, a language and up to 3 files of Jess's `files/` folder, 5 MB together.
- **From** the account the thread is in. A new email leaves from the account of its item's space, or the only one there
  is; otherwise Jess asks.
- **What the writer is told** (`writing.py`, `knowing.py`): the last 8 emails of the thread, each checked for
  [orders](outside-words.md), the pages of the people it goes to and of their companies, the items linked to the thread
  with their projects' pages, and [how you write](writing.md). Each is noted among the run's sources, and a run that
  finds the draft again with `mail_find` takes them as its own. When the email it answers seems to give orders, or can't
  be checked, nothing is written.
- **The language** is that of the email it answers. Code looks at the answer, and has it written again once when it is
  in another.
- **One draft for a thread:** a change is made to the draft there is, from its text as it is in Gmail now, by the
  version read. `POST /api/mail/drafts/{id}/change` with what to change opens the chat that does it, and the draft's
  card says the new text.

## Its card

`sending.py`, the effect `mail.send`; `offering.py`, the kind `mail.draft`.

- **To send:** the card shows the account, each recipient, the subject, the text and the files, read from the draft
  itself. The text a yes sends is in the payload (`quoted`), so the approval's frame shows it. The whole message is
  `beside`, in `message`, with `email_id`, the email it answers: `GET /api/mail/emails/{id}` reads that one from the
  mailbox, as text, and keeps none of it. "Don't ask again" names the recipients.
- **Drafts only:** with sending off or not granted, or a draft of more than 6 recipients or 3 files, or one Jess can't
  show whole, the card is no approval. It opens the draft in Gmail, and says the same warnings.
- **No** takes Jess's draft out of the mailbox once Undo is no longer offered (`leaving.py`): 10 seconds later for a
  card to send, at the next read of the mailbox for one of drafts only. A draft you edited stays, and is yours. On an
  email that [asks again](mail-follow-ups.md#asking-again), the no is "Wait a week".
- **Unanswered,** a card to send ends after a week, which takes the draft out too. A card of drafts only stays until you
  answer it, or send or delete the draft.
- **"Keep it in Gmail",** the yes of a card of drafts only, which the Inbox doesn't draw, leaves the draft to you: Jess
  no longer follows it.

## Sending

- **What a yes is for:** the draft, its version, everyone it goes to, the subject, the text, the HTML form and the files
  (`MailSend` in `shared/mail_contract.py`). Any edit is another version, so an edit between your yes and the sending
  asks again.
- **`secrets` reads the email itself** (`shared/email_content.py`): what it says must be what the grant or the claim
  holds, and every recipient must be declared. An email with an HTML form is read only when that form has the same words
  as the plain one, each of its links written out in it, and no image from elsewhere. Otherwise it can't be shown whole,
  and is yours to send from Gmail. Without a yes, once the run has read an email, only rules naming every recipient let
  it out.
- **How it leaves:** by Gmail's `messages/send`, with the bytes of the draft that was checked. `drafts/send` would send
  whatever the draft says by then, and is always refused. The draft is then deleted.
- **Once:** the draft is marked `sending` before anything leaves. After no answer, the email is [looked for](effects.md)
  in Sent before you are told anything, by a job when the run is stopped meanwhile, and is never sent again.

## In your mailbox

`following.py`, job `mail.follow_drafts`, after each read of the mailbox.

- **Edited in Gmail,** the card says what the draft says now, as a new version: an answer to the old one is refused.
- **Sent or deleted there,** the card closes.
- **What you changed** in a draft that left is given to
  [what is learned from your corrections](writing.md#from-your-corrections), then neither text is kept (`learning.py`).
- **An email Jess sent** isn't you [getting in touch](people.md#those-you-wrote-to), and its words aren't yours.

## Confidentiality

`jess/commands/effects/threads.py`, with the [other checks](effects.md#confidentiality).

- **A thread belongs** to the people in it and their companies, and to the project of any item linked to it. An item is
  linked by having been taken from one of its emails.
- **Anything else the run read** is a warning on the card, and the card shows whatever your rules say.
- **A file you didn't name** in your message is a warning too: nothing on the card says what is in it.

## A message Jess can't send

`hand_off.py`, kind `messages.hand_off`: the text on a card, with a link that opens WhatsApp with it filled in. It is on
[the send list](brief-and-wrap.md#the-send-list) until you open or skip it. The link is there only when you confirmed a
number of theirs, written in the international form. Nothing leaves from Jess.

The card keeps whom it is for, and the run and chat that wrote it. `POST /api/mail/messages/{decision_id}/change` with
what to change opens the chat that writes it again (`message_hand_off` with `decision_id`): the same card says the new
text, while it is open, and the new run takes on what the one before had read, and its taint.

## Kept

`mail_drafts` has a draft's ids and version, the run and chat that wrote it, what Jess wrote and what it says now, until
it is sent or gone. Its texts go once they were learned from.

## Tests

`tests/test_mail_replies.py` (from the email to the fake Gmail and back: one draft, edits, sending once, a send cut
short, drafts only), `tests/test_mail_confidentiality.py` (another client's notes, files, what is learned, the hand-off)
and `tests/test_google_mail_sends.py` (what `secrets` refuses). How well models write: the job `drafting` of the
[model benchmark](../guides/model-benchmark.md).
