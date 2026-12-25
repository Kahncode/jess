"""
What you add, typed, spoken or shared (features §5, tech §1.16), kept until it is sorted.

- `views`: a capture as the API shows it, and reading them.
- `files`: the folder of the recordings and pictures, with the check of what each really is.
- `adding`: a line, a text or a file, stored once under the id its device gave it.
- `changing`: the text you read first, try now, delete.
- `sound`: a recording cut in pieces a provider can answer in time.
- `transcribing`: the job that turns a recording into text, and the one that deletes the files no longer needed.
"""

from jess.commands.captures import adding, changing, files, sound, transcribing, views

__all__ = ["adding", "changing", "files", "sound", "transcribing", "views"]
