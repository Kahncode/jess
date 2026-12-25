# Captures

What you add, kept until it is sorted ([features §5](../spec/features/02-onboarding-and-capture.md), [tech §1.16](../spec/technical/01-backbone.md), [§6.3](../spec/technical/06-providers.md); D108 to D110, D114, D115; migration 0045). `jess/commands/captures/`, `/api/captures`, table `captures`. Part of the [backend](backend.md). Nothing sorts them yet: they wait, `to_sort`. `tests/test_captures.py`, `tests/test_transcribing.py`.

- **Once:** the device gives the id, which is also its idempotency key. The same id again answers what is there, whatever its key, and two at once take turns.
- **A typed line** (`POST /api/captures`) makes a candidate item in the same command (`captures.add_line`), with its project, labels and priority. The capture keeps them too, as said by you. Undoing it removes both. A text of several lines or over 500 characters, and any text pasted or shared, waits as one capture, with no item.
- **What no longer exists** of what was said beside it, such as a project removed since, is left out. Without a space, it goes in your first one. While you have no space at all, as when the setup was skipped, a typed line waits as a capture with no item.
- **Outside material:** all but `typed` and `voice`. The code decides, not the device, and a constraint holds it.
- **A file** (`POST /api/captures/{id}/file`) is the body itself. Its first bytes must agree with its type (`files.py`): webm, ogg, mp4, wav, flac, mp3 or aac up to 64 MB, or jpeg, png, webp, gif or heic up to 20 MB. It is in the folder `captures.root` names (`/srv/jess/captures`), under the capture's id.
- **States:** `waiting` for its text, `failed` with a code, a reason and the next try, `to_read` by you (read first), `to_sort`. `PUT …/text` sends the text you read, `POST …/try` tries now, `DELETE` removes it and its file for good, but is refused (409 `became_item`) once it is an item.
- **Live:** the table isn't recorded by the command layer, as undoing a transcription couldn't bring the recording back. A trigger of its own writes the event `captures` when one is added, removed or changes state.

## From recording to text

The job `captures.transcribe` (`transcribing.py`):

- **Pieces** (`sound.py`): decoded with PyAV as the kind of file it is and no other, then cut every two minutes at most, in the middle of the quietest 300 ms of the last 30 seconds. They follow each other with nothing left out or twice. The text of each is stored as it comes, so the next try starts after it.
- **The call** (`jess/ai/speech.py`): through `secrets`, to `POST /audio/transcriptions` with zero data retention asked for, reserved in the ledger by the length of the sound and settled at OpenRouter's figure. A recording you made counts as typed, so no limit stops it (D99); a shared one is refused at a limit.
- **Failure:** the file stays, and it goes again after 30 s, 1, 5, 15 and 60 minutes, then every hour. `unreadable_recording`, `nothing_heard` and `recording_lost` wait for you.
- **One job at a time:** a job holds a capture for five minutes, renewed at each piece. One cut short is taken over after that.
- **Success:** the job `captures.tidy`, queued with the text, deletes the file. It also sweeps what a failed upload left over an hour ago.
