# User A: agent and second brain, system audit (Dec 2026)

Written by User A's own agent from a check of the live system on 15 Dec 2026. Anonymized; money, client names, hostnames and personal notes are excluded. [V] = verified (configs, files, logs, Task Scheduler), [I] = inferred.

## TL;DR
- **Setup:** Claude Code on one Windows PC, working inside a markdown vault (Obsidian format, synced through Google Drive).
- **Daily loop:** 02:00 ingest (mail, calendar, transcripts, chat, notes) into `raw/`, distilled into a wiki of about 370 pages on people, companies and topics. 06:00 morning brief. 19:00 end-of-day wrap.
- **How the user uses it:** a small local web app for the brief, chat and an approval outbox. Mail is sent through the Gmail API only after the user clicks Approve.
- **Business data** (CRM, accounting) is queried live, never copied into the vault.
- **Memory:** 4 overlapping layers (vault wiki, local agent memory, a shared memory server, session-log search).
- **House of cards: 6/10.** The core loop and the outbox are solid. Weak spots: one PC, one VPN, about a dozen integrations patched by memory notes, and 4 of 10 scheduled jobs failed on their last run without anyone being told.
- **Top fixes:** make job failures loud, put the vault under real version control, keep one memory home.
- **Advice for Jess:** copy the loop, the "query live, never mirror" rule and the approval outbox. Skip the sprawl.

**House-of-cards score: 6/10.** Complexity 8, fragility 6, maintenance 7, duplication 6, recoverability 5 (10 = hard to recover).

## 1. Overview [V]
Everything runs as Claude Code on one Windows PC, working inside a markdown vault (Obsidian format) synced through Google Drive. Scheduled jobs run headless Claude (`claude -p "run skill …"`) several times a day. They pull mail, calendar, meeting transcripts, chat and notes into `raw/`, distil them into a wiki of people, companies and topics, and write a daily brief. The user reads the brief, chats and approves outgoing mail in a small local web app. Nothing goes out without approval: mail is drafted to files and sent only when the user clicks Approve.

## 2. Components
- **Claude Code:** the harness for everything, interactive and scheduled. Used daily. [V]
- **Vault:** inbox, raw, wiki, projects, operations, archive. About 4,400 files. [V]
- **Skills:** 18 vault skills: ingest, brief, end of day, meeting prep, drafting, follow-ups, sales prep, devblog. The sales ones failed on their last run. [V]
- **Hooks (PowerShell):** [V]
  - a shell guard and a Slack-write block;
  - a vault-touch log, a backlinker and a CRM sync;
  - a duplicate-page check on every prompt, and an orphan flagger.
- **Web UI** (Python/Flask, its own scheduled task, LAN sign-in by token): brief, a chat that runs Claude turns server-side, and an Outbox with approval. Over 100k requests this month, partly from an e-reader wall dashboard polling it. [V]
- **Outbox sender:** sends approved drafts through the Gmail API in business hours. No model in the send path. 21 sent so far. [V]
- **Shared memory server:** a small VM on a private VPN, with team and private stores. It was unreachable on the morning of the audit. [V]
- **Session-log search:** full-text search over every past Claude session, archived nightly to a NAS. The last nightly archive failed on the network. [V]
- **Local accounting MCP:** read-only, feeds the brief's money section. [I]

## 3. Agent [V]
- **Instructions:** a global CLAUDE.md (workflow, safety, memory rules), a vault CLAUDE.md (folder ownership, page shapes, never-do list, integration rules) and one SKILL.md per job.
- **Tools:** claude.ai connectors (mail, calendar, Drive, Slack, meeting notes, Notion, e-signature and more) and local MCP servers (CRM, accounting, bank feed, log search, infra checks). Also many unrelated ones for other work.
- **Permissions:** read tools are allow-listed. Sends and calendar changes ask first.
- **Models:** jobs call `claude -p` without a model, so they use the account default. Sub-agents run on the current Opus. Monthly cost left out.

## 4. Second brain [V]
- `0_inbox`: the user's drops, plus outgoing drafts waiting for approval (68 files).
- `1_knowledge/raw`: written only by sync jobs, never edited or deleted, one date-named file per source item (2,152 files, 131 MB).
- `1_knowledge/wiki`: Claude writes it to fixed page shapes. People 114, companies 215, topics 39.
- `1_knowledge/reference`: facts about the user. Only the user edits it; Claude may only suggest changes.
- `2_projects`: about 1,000 daily briefs plus work folders.
- `3_operations`: sync scripts, hooks, web UI, logs.

Ways in:
- scheduled ingest (most of it);
- inbox drops;
- the agent filing things from chat.

Structured business records (CRM pipeline, client database, accounting) are deliberately not copied in: they are queried live so they can't drift.

## 5. Memory and retrieval
- **Vault wiki + raw:** written by ingest, end of day and chat. Every skill reads them; the researcher skill reads the wiki first, raw second. A hook lists matching wiki pages on every prompt. [V]
- **Claude Code local memory:** about 166 one-fact files plus a one-line index. The agent writes them after corrections. Every session loads the index. [V]
- **Shared memory server:** semantic search with project and topic tags. Agents on every team machine write to it and search it at task start. [V]
- **Session logs:** full-text search, used to check where an old memory came from. [V]
- **Instruction files:** always loaded. [V]

**Overlap:** the same lesson can sit in local memory, the shared server, a CLAUDE.md and `tasks/lessons.md`. The rules say the shared rulebook wins and local memory is only a fallback, yet local memory has grown to about 166 entries. [V]

**Staleness:** the rules say to supersede old facts on write, date anything that decays, and treat recalled facts as leads to check. A weekly job merges duplicates on the server; whether that keeps pace is [I]. Memories titled "FIXED" or "REVIVED" show corrections happen, but by hand.

## 6. Skills [V]
Vault skills exist once, in the vault. User-wide skills for unrelated work live in the home folder. The duplication is in instructions instead: the vault CLAUDE.md restates the global workflow rules, and both summarise the shared rulebook.

## 7. Interfaces [V]
- **User to agent:** the terminal, the web UI chat (phone and laptop on the LAN), and ticking items in the brief, which a mid-morning job carries out.
- **Agent to user, unprompted:** the morning brief (calendar, priorities, follow-ups, pipeline, money flags, infra alerts), meeting-prep notes, drafts waiting in the Outbox, an e-reader wall dashboard and a weekly devblog draft. It never messages the user by chat or email on its own.

## 8. Scheduled jobs and integrations [V]
| Job | When | What | Last run |
|---|---|---|---|
| Nightly refresh | 02:00 | Transcripts, mail, calendar, chat and notes into raw and the wiki | OK |
| Morning brief | 06:00 | Calendar, wiki, CRM, accounting, bank and infra into the brief and meeting prep | OK |
| End of day | 19:00 | Today's meetings and mail into the wiki, tomorrow's brief seed, CRM activity log | OK |
| Devblog draft | Fri 15:00 | The vault's week into a draft row in the team's Notion | OK |
| Sales prep check | Daily | CRM stage changes into prep docs | ERROR |
| Cold outreach | Daily | New CRM deals into outreach cards | ERROR |
| Social-network refresh | Weekly | Contacts | ERROR |
| Session-log archive | 03:30 | Logs to the NAS | ERROR (network) |
| Web UI, daily backup | — | — | OK |

CRM writes are limited by rule: the agent may log activities, add people, and move deals forward only on evidence. Deal value, won/lost and deletions stay with the user. Mail goes out only through the approval outbox.

## 9. Models and cost
Account default model for jobs; Opus for sub-agents. Monthly cost left out on purpose.

## 10. Data flow
```mermaid
flowchart LR
  S[Mail, calendar, transcripts, chat, notes] -->|02:00 ingest| R[raw/]
  R -->|synthesis| W[wiki/]
  CRM[(CRM, accounting, bank: live only)] --> B
  W --> B[06:00 brief]
  B --> UI[Web UI and e-reader]
  M[User] -->|chat, ticks| UI
  UI -->|Claude turn| A[Claude Code + skills]
  A --> W
  A -->|drafts| O[Outbox]
  O -->|Approve| G[Gmail API send]
  A <--> MEM[(Memory: local + shared)]
  E[19:00 end of day] --> W
  E --> B
```

**Capturing something new:**
1. A call is transcribed by the meeting recorder.
2. At 19:00 the end-of-day job writes the transcript to `raw/`.
3. It extracts actions, updates the person and company pages, logs the call in the CRM, and seeds tomorrow's brief with what the user owes.
4. If a reply is needed, it drafts one into the Outbox. Nothing leaves until the user approves it.

**A question that needs the second brain** (e.g. "what did we agree with X about project Y?"):
1. A hook lists the matching wiki pages.
2. The researcher skill reads the person and company pages, then the raw transcript for exact wording.
3. It answers with a file path for every claim.
4. Anything about the pipeline or invoices is queried live in the CRM or accounting, not read from the vault.

## 11. Safety
- **Acts without approval:** vault writes, CRM updates within the rules, Notion drafts, labels. Mail, Slack writes, calendar changes and money sit behind an approval step or a hook. [V]
- **Prompt injection:** the exposure is real. Every email, transcript and chat message ingested is text the agent reads with write tools in reach. Mitigations: the outbox approval, the Slack-write hook, a shell guard, and a rule to treat fetched text as data. There is no quarantine model. [I]
- **Backups:** Drive sync and version history, a daily backup task (OK on the audit day), session logs to a NAS. The vault's git repo tracks no files, so the vault has no version control. [V]
- **If the PC disappears:** the vault survives in Drive and the business systems are untouched. Rebuilding by hand means every job, the web UI, the hooks, secrets in the user environment and the local MCP servers. [I]

## 12. Fragility
- **Single PC:** sleep, a Windows update or an expired login means no brief. A memory note exists for "not logged in after wake". [V]
- **Private VPN:** the shared memory server and the log archive both failed on the audit morning for the same network reason. [V]
- **Connector quirks:** dozens of memory notes on them (search returns only the tail, bots hidden, labels can't be written, transcripts split). Each was learned by a failure, and each is upkeep. [V]
- **Silent failures:** 4 of 10 scheduled tasks ended in an error on their last run. Two of them left no line in the sync log. [V]
- **Drive sync:** a duplicate " (1)" copy of the vault folder exists, and a memory note exists only to say which one is live. [V]

## Verdict: 6/10
The core holds up:
- `raw/` is append-only and wiki pages have fixed shapes;
- business data is queried live;
- nothing goes out without approval.

It falls short of surviving a month of neglect because it hangs on one PC, one VPN and about a dozen integrations patched by memory notes, and failing jobs tell no one.

**Earns its keep:**
- the ingest → wiki → brief → end-of-day loop;
- the approval outbox with Gmail API send;
- the "query live, never mirror" rule;
- session-log search.

**Dead weight or doubtful:**
- the sales-prep and cold-outreach jobs (failing, probably unread);
- the weekly social refresh;
- four overlapping memory and instruction layers;
- leftover backfill scripts.

**A simpler rebuild would:**
- keep the vault layout, the three daily jobs, the outbox and live queries;
- merge local memory into the shared store, and the two CLAUDE.md files into one plus the rulebook;
- drop the sales and social jobs until someone reads them, and the backfill scripts.

**Top 3 fixes:**
1. Make job failures loud: every run writes a result line, and any error leads the next brief.
2. Put the vault under real version control so a bad synthesis pass can be rolled back.
3. Pick one memory home, and move connector quirks into the skill that uses the connector.

**For Jess:** copy the loop, the "query live" rule and the approval outbox. Skip the sprawl.
