# Jess — Technical spec §6: Pluggable providers

Part of the technical spec; see [00-overview.md](00-overview.md) for the file map and glossary. `§n` = technical spec
section; [features §n] and [user-c §n] are explained in the [spec README](../README.md).

## 6. Pluggable providers (agreed, first pass)

### 6.1 Vault: an encrypted store inside `secrets` (nod-style)
- **No separate vault product.** The `secrets` container keeps a small encrypted table (its own SQLite file in `vault/`)
  holding tokens, API keys and website logins. Values are encrypted with a **standard library**, never home-made crypto
  [features §18]: **XChaCha20-Poly1305 with associated data** (PyNaCl's AEAD), a random nonce per value. Each secret is
  tagged with the connection it belongs to, and the broker only uses a secret for its own connection.
- **Each value is bound to its row:** the associated data is `(vault version, user, connection, secret id, kind)`, so a
  value copied into another row or connection fails to decrypt (nod binds owner, origin and entry the same way).
- **Same approach as nod**, whose server holds an encrypted vault and the keys, with no separate key service; Jess keeps
  it in its own container, apart from the agent (§1.2).
- **Vault master key:** a root-only file on the host (`config/`), mounted read-only into `secrets` only. Generated on
  first run; its copy goes in the recovery kit; **never in the bucket** (§2.8). A restart needs nothing from you.
  - **Key file checks** at every start: owned by the expected user, not readable by group or others, a regular file and
    not a symlink (opened with `O_NOFOLLOW`).
  - **A key-check row** (a known value encrypted with the key) tells "wrong key" apart from "damaged data".
  - **Never a new key over existing data:** `secrets` refuses to generate a master key when encrypted values already
    exist, so a missing key file can't silently orphan the vault; it starts in the "vault can't be opened" mode instead
    (§2.8, level 4). Only `sudo jess new-vault` starts a new vault, and it keeps the old one and its key file (D73).
- **Secret inventory (unencrypted, in Postgres):** one row per secret, written whenever a secret is added, changed or
  removed. It holds everything except the value:
  - name and kind (OAuth token, API key, website login, card, bot token, bucket key);
  - the connection and space it belongs to, and the scopes granted;
  - **allowed hosts**: the destinations where the broker may send this secret, and where `egress` may swap it in for
    sandbox code (§1.4). `secrets` checks its own copy, encrypted with the value, never the inventory's;
  - created, last used, expiry if known;
  - **how to get it again**: re-run the sign-in for that connection, or a short instruction and link ("OpenRouter → Keys
    → Create key"; "Slack app 'Jess Work' → OAuth & Permissions").
  - **How it is written:** `secrets` can't reach Postgres, so it notes every change and use in its own store, in the
    same transaction; `jess` records each once in the inventory and, but for uses outside a run, in Activity, then
    `secrets` forgets it.
  - **Not in it:** the key that signs notifications (§3.12). `secrets` makes it itself and makes another if it is lost,
    so there is nothing for you to give again.
- **Secure field (D66):** `secrets` gives a one-time path, valid 10 minutes; the browser posts the value to it, and
  `jess` passes the bytes on without reading, logging or storing them. The answer says only that the key is saved.
- **What the inventory is for:**
  - the Connections screen: each connection's own secrets, and those of no connection under Keys and logins (names,
    where used, last used, rotate, delete; values never shown) [features §18b, §22];
  - **the reconnect checklist** after a restore where the vault can't be opened (§2.8, level 4), or after you rotate
    everything following a suspected leak: one card per secret with what it was for and a button that opens the right
    sign-in or a secure field; Jess ticks each one off with a test call, and anything needing a missing secret waits
    until it's back;
  - expiry warnings (a token that expires within a week becomes a "reconnect" card before it breaks).
- **Rotation:** `sudo jess rotate-key` re-encrypts all values with a new master key inside `secrets`, then asks you to
  save the new recovery kit.
- **Audit:** every secret use in a run is recorded, each one (which connection, which run, which effect, which host for
  placeholder swaps) in Jess's Activity and `effects` journal; values are never shown. A use outside a run, such as a
  calendar read or a copy to the bucket, isn't in Activity: it only moves the secret's last use in the inventory (D82).
  A secret added, replaced or deleted always is.
- **Not chosen:** OpenBao (a full Vault-style service with unsealing, policies and its own upgrades; more than one
  person needs), Infisical (needs PostgreSQL and Redis), Vaultwarden / Bitwarden as the machine vault (a password
  manager hands credentials to people, not processes). Password managers are an **import source** for website logins
  (D218): you give the CSV file each of them can export to `secrets`, as in a secure field. It finds the address, the
  name and the password by the columns' names, shows you the sites and names, never the passwords, and keeps the ones
  you tick. The file stays in memory and is dropped.
- Trade-off accepted: root on the VPS can decrypt the vault, but root on the VPS can already read everything.

### 6.2 Brain: our repo as the record, GBrain as the index
- **One brain**: plain Markdown in the data repo's `brain/` folder (§1.13), with wikilinks and frontmatter. The repo is
  the record; GBrain is only the retrieval layer (hybrid keyword and vector search). Pages carry a project/person in
  frontmatter, which the confidentiality check uses, and each fact carries its confidence (`stated`, `inferred`,
  `claimed`) and source in metadata [features §16].
- **The core facts page** (§4.5) is an ordinary brain page with a size cap, loaded into every run.
- **GBrain runs in its own `brain` container** (it's a TypeScript/Bun app), pinned to a stable release, on its built-in
  database in `index/` (D137). It is reached only by `jess`, over MCP, with a token that reads.
  - **It reads `data/`, mounted read-only,** with `brain/` as its source, and picks up each commit within seconds,
    deletions included. Jess commits each change to the brain at once. The index is disposable: Jess has it rebuilt when
    it is missing or its embeddings model changed.
  - **Its embedding calls go to `jess`**, which makes them through `secrets` with the `embeddings` role's model, in the
    ledger. It has no key and no other way out.
  - **Only its typed results are read:** GBrain's notices and instructions for agents never reach a model.
  - When it doesn't answer, search falls back to the words in the files, and says so.
- **The brain curator** (D172) is a weekly routine of its own. Code finds the candidates (dead links, pages about the
  same person or thing, facts that may contradict); a run then sees one group of pages at a time, so its context stays
  small. Links and merges of pages Jess wrote are applied through the brain's commands, with undo; the rest is a
  proposal on the page. A run that read claims is tainted, so its corrections are proposals too (D136).
- **We use GBrain's search, not its skills or crons.** GBrain ships dozens of agent skills (ingest, enrichment, a daily
  task manager, a cron scheduler…) that overlap Jess's task model, time engine and trust rules. Jess writes through its
  own brain interface (remember, recall, link, correct, forget), with sources and confidence.
- **Never overwritten blindly:** before writing a page, Jess checks the file hasn't changed since it read it; if it has,
  it reads it again and applies its change again. A save of yours over a newer version shows both.
- **A change made on the server by hand** is committed as "outside edit" before Jess next writes to the brain, and each
  night. It counts as yours.
- **Trial:** [gbrain-trial.md](../../research/gbrain-trial.md), 26/12/26.

### 6.3 Speech to text: cloud model role, self-hosted Whisper as an option
- **Default: a cloud model behind the `speech_to_text` role**, through OpenRouter's transcription endpoint. When you
  pick your models at onboarding, Jess takes the cheapest one on the live list that transcribes, without a question;
  Settings changes it (D107). Only models offered with zero data retention count, compared by what a second of sound
  costs (D115), and each request asks for it. Best quality, costs cents per hour of audio. Multilingual dictation
  (EN/FR/ES) is part of the role's evals.
- **Long recordings** are cut on the server in pieces of two minutes at most, each in a silence, so a provider answers
  in time and no word is lost (D114). The text of each piece is kept as it comes: another try pays for the rest only.
- **When it can't be done**, the recording is kept, the capture says why, and it is tried again with the backoff of
  §3.1, then every hour. A recording that can't be read, or in which nothing is said, waits for you.
- **Option: self-hosted Whisper on the VPS** (faster-whisper): audio never leaves your server, free; slower on long
  dumps without a GPU.
- **On the phone itself: not planned.** In a web app it means a large model download, battery drain and smaller, less
  accurate models; native apps do this much better.
- Audio is deleted after transcription unless you keep it; costs appear in Activity [features §9].

### 6.4 Wallet
One interface, and three ways to pay behind it. Code picks the first one that the shop takes and you set up, in this
order (D216):
1. **A payment system made for agents.** None is built until one can be used by a person
   ([payments-notes.md](../backlog/payments-notes.md)); the interface takes the approved order and gives back a receipt,
   so that one fits.
2. **Your card, in the vault.** The number, name and expiry date are secrets of kind `card`. The security code is never
   stored: you type it in a secure field when you approve, and `secrets` drops it once used, or after 15 minutes.
3. **You pay.** Jess fills the cart and hands the page over to you.

**From the cart to the payment:**
- **Filling the cart** is a run with a browser and no way to pay: it stops at the order summary. Code, not the model,
  keeps what it read there as a typed order: shop and page origin, each item with its quantity and price, delivery,
  taxes, the total in minor units with its currency. An order with no total or no currency can't be approved.
- **Approving** (§1.5, D118, D215): the card is built by code from that order. Your passkey signs its hash, and
  `secrets` checks it.
- **Paying** is another run, started by the approval, for that order alone. If the cart is no longer there, it is filled
  again. Before the last click, code reads the summary again and compares it with the order: another shop, item,
  quantity or currency, or a higher total, stops it, and a new card shows what changed. A lower total passes.
- **The card's fields** are filled by `secrets` through the browser, never by the model, only on the shop's origin or
  that of the payment frame recorded with the order. The model gets the page with these values masked, and no picture of
  it while they are there.
- **Your bank's check** (3-D Secure) is a handoff to you.
- **Interrupted:** a payment that was running becomes `uncertain`. Jess never pays again by itself, and tells you to
  look at the shop or your bank (§1.5).
- **Who can pay:** only the run an approval started. Chats, routines and sub-runs can fill a cart and propose.
- **The record:** `purchases` keeps the order, the approval, the way it was paid, the shop's own order number and its
  confirmation page.
- **Test cases** (nod's): just over the total; quantity times price; a changed currency; a swapped payment frame; a page
  whose total changes after the approval.

### 6.5 Speech from text, and live conversation
- **Reading aloud** (D132) [features §22]: a model role, `text_to_speech`, with the same rules as `speech_to_text`
  (§6.3): zero data retention, costs in the ledger. Several voices on OpenRouter keep nothing (checked on 26/12/26). It
  is an optional pick; without it there is no Listen button. Audio is made when you press play, streamed, and not kept:
  a long text goes in short parts, each asked for shortly before it is heard, so stopping costs little (D176). At a
  spending limit it stops, and says why. A briefing's audio can be made in advance, as a setting.
- **Live conversation:** speech to text, the chat's own turn and speech from text, one after the other, so that tools,
  grants and limits are those of the chat (§1.3). You can interrupt it. A card that needs approval is read out and waits
  for a tap; a voice never approves.
- **Spike before it is built:** the delay before Jess answers, on a computer and a phone, and a web app's microphone
  with the screen locked. A single speech-to-speech model is considered only if the chain is too slow and its tools can
  go through Jess's harness.
