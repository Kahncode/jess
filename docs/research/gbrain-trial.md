# GBrain trial (26/12/26)

The brain spike of M9: does GBrain work the way Jess needs, and does it answer better than a plain Postgres search?

**Setup:** GBrain `stable-v0.60.887.0` in Docker on an Apple silicon Mac, on its built-in database (PGLite), read-only root, no way out but a relay that let embedding calls through. 188 invented notes in English, French and Spanish, of which 158 only there to distract, and 34 questions, each with the page that answers it. Both sides used `baai/bge-m3`. The baseline was PostgreSQL 18 with full text and pgvector, their rankings merged, written for the trial in some 20 lines and not tuned. Neither had a reranker.

| | Right page first | In the first three | In the first five |
|---|---|---|---|
| GBrain | 29 of 34 | 33 | 34 |
| Plain Postgres | 23 of 34 | 31 | 34 |

- GBrain was ahead on questions in other words than the note's (9 of 10 against 5) and in another language (5 of 7 against 3). Postgres was ahead on facts that had changed (5 of 5 against 4).
- One small set of short, invented notes. It doesn't tell how either does on thousands of real pages. The owner's Hermes vault wasn't used.

**What was learned about running it**
- **Offline and read-only:** works, with embeddings alone going out.
- **Reading a git repository,** as it is meant to be used: with `sync.on_commit` on, an edit, a new page and a deletion in one commit were all found 1.4 seconds after we began to look. The first trial missed commits only because this setting is off by default. This run was on a Linux volume, without embeddings, and the folder wasn't mounted read-only: both were checked together afterwards, below. The first read of 188 pages took about two minutes.
- **A plain folder,** without git, keeps the page of a deleted file.
- **Sending it pages over MCP** (`put_page`) also works: 188 pages in 13 seconds, answers as good, an edit found in about 2 seconds. Text and titles then come back wrapped as quoted material.
- **Writing facts itself** (`remember`) was refused in our setup (`Cannot reserve the physical checkout privately`). We didn't look for the cause. Its format is a table of 10 to 15 columns, and a forgotten fact stays in it, struck through.
- **Links:** a page sent before the one it links to had no link to it. Bare names (`[[Contoso]]`) need `link_resolution.global_basename`.
- **Its answers carry notices and instructions for an agent**, an advertisement for its hosted service among them. Only the typed results may reach a model.
- **Memory:** 400 to 630 MB. A start takes under 15 seconds. The image is 1.3 GB, unoptimized.
- **Its functions are pinned to the `public` schema**, so it can't have a schema of its own in Jess's database.
- **OpenRouter's list doesn't say which languages an embeddings model knows.**

## Read-only, commits and embeddings together (26/12/26)

Checked before building the `brain` container (issue 258), on the same release: it works, and GBrain reads the pages where they are, with no copy and nobody asking it to sync.

**Setup:** Linux x86-64, outside Docker, as there was none on the machine. The data folder had its write permissions removed, for a user that isn't root; the mount itself is checked by CI's stack job, by words. `sync.on_commit` on, a git repository with the pages in `brain/`, up to 300 invented pages, and a fake embeddings service in the place of `jess`. So nothing here says how good the answers are.

| After the commit | Seen by a search in |
|---|---|
| A page added | 1.7 to 2.5 s |
| A page changed | 2.8 to 3.5 s |
| A page deleted | 2.6 to 4.5 s |
| A page added while the embeddings are refused | 1.7 s, by its words |

- **The source must be a classic one.** By default GBrain claims the folder and writes files in it and beside it, which fails when it is read-only (`Cannot reserve the physical checkout privately`). That is also why `remember` was refused above. With `gbrain init --db-only` it claims nothing, and `GBRAIN_NOTIFIER_CLASSIC_SOURCES=brain` makes it watch the commits all the same. The folder's git state stayed clean.
- **Refused embeddings** are tried again by GBrain itself, after 5 s, 15 s, 60 s and so on. It caught up alone once they were allowed.
- **A new index** takes about 25 seconds with a few pages. 300 pages were read and embedded in 46 seconds, with a service that answers at once: a real one is slower.
- **It takes** some 870 MB of memory. Killed without warning, it started again on the same database.
- **Its answer to a question** is a list of results, then parts written for agents: advice, warnings, commands to run. It doesn't always tell whether the question was compared by its meaning: numbers it has already are used again without a word.
- **Some folders are left out of its search** by their name, such as those of tests and archives.
