"""
The Google adapter (tech §5.1): Google's REST APIs, behind Jess's own interfaces.

- `answers`: a Google answer read as its content, or as one of Jess's typed problems.
- `calendars`: the Calendar API's calendar list.
- `contacts`: the People API: whether your contacts can be read.
- `mail`: the Gmail API: new mail, threads, search, labels. `messages`: one email read; `mail_text`: its text, and which
  part of it is quoted; `drafts`: a draft read, written, changed and deleted.
- `events`: its events, whole or what changed.
- `writing`: one event written, changed or deleted, and the Jess calendar made.

Only `jess.providers.registry` imports it.
"""
