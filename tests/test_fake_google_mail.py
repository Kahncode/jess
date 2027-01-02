"""The fake Gmail: what it answers when it has nothing to give, and its emails as days go by."""

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime, parsedate_to_datetime

from fastapi.testclient import TestClient

from tests.fake_google.server import create_app
from tests.test_fake_google import Caller

AT = datetime(2026, 12, 14, 9, 30, tzinfo=UTC)


def test_every_email_is_older_by_the_days_that_passed() -> None:
    """And nothing of it is new to whoever reads the mailbox."""
    app = create_app()
    box = app.state.google.accounts["1001"].mail
    box.receive(at=AT, headers={"Date": format_datetime(AT)})
    before = box.position

    assert TestClient(app).post("/control/accounts/1001/pass-days", json={"days": 8}).status_code == 204

    (email,) = box.messages.values()
    (date,) = [each["value"] for each in email["payload"]["headers"] if each["name"] == "Date"]
    then = AT - timedelta(days=8)
    assert (int(email["internalDate"]), parsedate_to_datetime(date)) == (then.timestamp() * 1000, then)
    assert box.since(before) == []


def test_an_answer_with_none_of_the_fields_asked_for_has_no_body() -> None:
    google = Caller("gmail.readonly")
    messages = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
    asked = {"fields": "nextPageToken,messages(id,threadId)"}

    nothing = google.ask("GET", messages, params=asked)
    assert (nothing.status_code, nothing.content) == (204, b"")
    assert google.read(messages) == {}
    google.account.mail.receive("Kick-off")
    assert len(google.read(messages, **asked)["messages"]) == 1
