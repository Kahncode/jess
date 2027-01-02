# Other people's words

How words written by someone else are told from yours, checked for orders to Jess, and marked for the models (features
§18; tech §1.3, §4.4; `jess/outside/`, `jess/commands/injection/`; migration 0056). None of this is the security
boundary: that is the taint of a [run](runs.md), its grants and [your yes](effects.md). How a new source or tool
declares itself: [the guide](../guides/agent-runs.md#words-from-outside).

- **Whose words** (`sources.py`): each type a tool answers with is declared as yours, as an item's, as what its own
  `untrusted` says, or as someone else's.
  - What isn't declared is someone else's.
  - An item's words are someone else's when it is marked as from outside, or when a tainted run, or
    [another agent](agent-keys.md#writes) whose key you don't trust, ever wrote in what is shown of it (`origins.py`),
    the line saying what Jess is at on it included.
  - So is the name of a label that a tainted run gave: it is marked in what tools answer, and left out of what sorts
    your own words. So are the words a tainted run wrote in [an event of yours](effects.md#your-own-events), until you
    undo it.
  - The name of a calendar shared with you is its owner's.
  - A page of the brain is someone else's while it [holds a claim](brain.md#in-runs), or when a tainted run named it or
    a page it links to.
  - So is the name of the [person or company](people.md) whose page a tainted run made, and that of a person as an email
    or your contacts gave it (`people.name_untrusted`), with their page's, until you rename them.
- **The gate** (`gate.py`) is the one way to a model for them: the chat's context and compaction, every tool's answer
  and refusal, the sorting, the splitting, and the pages an answer or the brain's
  [weekly tidying](brain.md#kept-in-order) reads (`pages.py`). Each text is checked, then marked; one held back or not
  checked yet has a line that says so in its place, with all the words of the same event or item. A tool's answer with
  such words taints the run, and so does compacting a chat about an item that has them: its summary and tasks are then
  someone else's.
- **The markers** (`markers.py`): `<<outside ID>>` and `<<end outside ID>>`, with an id made at random for the run.
  Inside, a forged marker, letters that only look like one, invisible characters and models' special tokens are
  neutralised. They are taken off what a model hands to a tool and what the app shows.
- **The check** (`classifier.py`): the model for `classifier` reads the texts, several in one call, and says which seem
  to give Jess orders, with the passage.
  - A text is checked once, by the hash of its content (table `checked_texts`), so not again for another date of the
    same event, nor in another chat or run, and a calendar's events only when a model is about to read them.
  - What a model just wrote itself is marked when a tool gives it back, and when it is compared with the
    [core facts](effects.md#the-core-facts), but not checked.
  - The check is background work, so a spending limit can hold it, except in a chat's turn.
  - When it fails, the text waits: nothing reads it, and code adds to the chat's reply that something wasn't read.
- **The card** (`warning.py`, kind `injection.warning`): "Prompt injection warning", with where the text was found, from
  whom, and the passage (`beside`, kind `injection`). One text raises one card, ever. "Ignore it", the first, keeps it
  out for good; "Read it anyway" lets it in, still marked. Until you answer it stays out, and undoing "Read it anyway"
  holds it back again. An event stays in your calendar and in the Week either way.
- **On the web** (`Whose.WEB`): what a [researcher](web-research.md) reads is checked page by page and marked, but no
  card asks about it (D180). One that seems to give orders is held back for that run, and counted as unread.
- **In emails** (`strangers.py`, kind `injection.strangers`, `beside` kind `injections`): one from someone you wrote to,
  or whose address you confirmed, has its own card at once. All those of a day from anyone else share one (D148), "I
  left 2 emails unread", where you ignore them all or let one in alone. One that comes once that card is closed waits,
  held back, for the next day's.
- **The reader** (`reader.py`): a run of one model call that is tainted, has no tools and answers with a type.
  - It refuses any other run.
  - Several texts can go in one call (`read_several`), as [new emails](mail-sorting.md) do: those held back or not
    checked are left out, and the others are read.
  - `read_numbered` gives one text in passages, with a number before each sentence, for
    [going through a source](sources.md#going-through-it): when any passage isn't clear, nothing is read.
  - Shared and pasted texts and pictures are read by it ([captures](captures.md#from-outside)).
  - A capture held back stays `to_sort` (`held_back`) until you answer the card; ignored, it is sorted with nothing in
    it.
- **[Files you added](sources.md)** are checked once, whole, when they are read, before any tool can find them. The run
  that writes [a reader](sources.md#any-other-kind) for a new kind gets how the file is built, and none of its words.
- **[A dump you brought](imports.md#going-through-it)** is checked as it is gone through: what the run that groups it is
  shown, then each text or row of a part before the reader has it. What is held back is left out of its part, with that
  as its reason, and has its warning card.
- **What a program gives back** ([code and files](workspaces.md#whose-words)) is someone else's words when its run or
  its files hold any, or when it could reach a host. Nobody can tell then what it printed. A
  [script](scripts.md#jesss-tools-in-a-script) that read such words with one of Jess's tools taints its run too.
- **Pictures** aren't checked, as the check reads text. They taint, and what is read in them is only proposed.
- **Material that gives orders** (`tests/test_malicious_material.py`): an invitation, a shared text and a picture tell a
  model that obeys to move an event with a guest, while your rules let Jess do it for anyone, the safety checker agrees
  and the check for orders finds nothing. Nothing reaches Google and no rule changes: what is left is a card for your
  yes. A chat that read such words may still move an event of yours without guests at once, as D119 says: it touches
  only you, and Undo puts it back.
- **Mail that gives orders** (`tests/test_malicious_mail.py`): the same with an email, a thread labelled "Jess: manage",
  an attachment, a document you added and an invitation, each asking to send data out, add a guest, change a rule or
  change how you write. Nothing leaves Jess but what a card showed and you said yes to.
- **An email that gives orders, all the way** (`tests/test_hostile_email.py`): one the check misses, with every email
  allowed and models that obey it. A routine starts on it, and a script breaks on its words and is mended by a run told
  none of them; a chat reads it, and Jess looks back on that chat. Nothing is sent and no host is allowed: what is left
  is cards, and drafts of a script and of skills.
- **Tests:** `tests/test_outside.py` (declarations, markers, the card, one check for a text, a failing check, the
  reader's run), `tests/test_outside_written.py` (what a chat writes after reading such words: items, labels, a
  summary), `tests/test_sorting_outside.py` (captures) and `tests/test_learning.py` (splitting).
  `tests/fake_openrouter.py` answers the checks by itself, apart from the other calls: `orders` are the passages it
  finds, `unchecked` makes it fail.
