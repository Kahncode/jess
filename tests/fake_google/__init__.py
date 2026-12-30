"""
A Google for tests, with invented accounts: its sign-in, its tokens, the Calendar, People and Drive APIs, and Google Maps.

Its first state is the recorded account (tests/recordings/google); a test sets the rest. It checks what Google checks
(the client, the code, once, its PKCE verifier and its address, the permissions, the etags) and remembers every request.

- `FakeGoogle` answers requests in a test's own process.
- `python -m tests.fake_google` serves it to the end-to-end tests' stack (`server.py`, tests/e2e/compose.yaml).

It is never in the image, and imports nothing of Jess.
"""

from tests.fake_google.answers import answer, calendar_page
from tests.fake_google.google import CALENDAR_LIST, CLIENT, CLIENT_SECRET, PROJECT, FakeGoogle

__all__ = ["CALENDAR_LIST", "CLIENT", "CLIENT_SECRET", "PROJECT", "FakeGoogle", "answer", "calendar_page"]
