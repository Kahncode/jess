"""Days go by in the fake Gmail: its emails are older, and nothing of it is new to whoever reads the mailbox."""

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime, parsedate_to_datetime

from fastapi.testclient import TestClient

from tests.fake_google.server import create_app

AT = datetime(2026, 12, 14, 9, 30, tzinfo=UTC)


def test_every_email_is_older_by_the_days_that_passed() -> None:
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
