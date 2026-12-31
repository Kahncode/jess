"""
Chats (features §9b; tech §1.8, §1.16, §4.5): turns run in the API, never in the queue.

- `store`: chats, their messages and items, and the turn at work, if any. `views`: as the app reads them.
- `sending`: what you write: keys taken out, then a turn, or a word to the one at work.
- `context`: what the model reads: the stable part, kept until the chat is compacted, and what is true now.
- `cards`: the Inbox cards a chat is about, one after the other. `cards_told`: as its turns read them.
- `compaction`: a long chat's start, saved in its items, then left out. `turn`: one turn. `turns`: those of this process.
- `work` and its `work_*`: long work handed to a run in the background, which reports in its chat.
"""
