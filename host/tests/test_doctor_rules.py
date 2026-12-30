"""The self-check of the rules `secrets` holds: the broker's for calendars, mailboxes and Drive, and those of notifications."""

from dataclasses import replace

import pytest
from fake_doctor_host import ROOT, run, safe_host


def test_a_broken_rule_for_writing_to_the_calendars_fails_and_is_named() -> None:
    host = safe_host()
    host.rules["inviting a guest"] = False
    code, results = run(host)
    found = results["calendar-writes"]
    assert (code, found["status"], "inviting a guest" in found["message"]) == (1, "failure", True)
    assert "emailing guests" not in found["message"]


def test_a_container_that_reaches_the_vault_or_a_broken_rule_of_the_notifications_key_fails() -> None:
    reaching, broken = safe_host(), safe_host()
    api = reaching.running[0]
    reaching.running[0] = replace(api, mounts=(*api.mounts, ROOT / "vault"))
    broken.pushes["a redirect isn't followed"] = False
    for host, said in ((reaching, "jess-api-1 mounts"), (broken, "a redirect isn't followed")):
        code, results = run(host)
        found = results["push-key"]
        assert (code, found["status"], said in found["message"]) == (1, "failure", True)


@pytest.mark.parametrize(
    ("rules", "check", "holds", "broken"),
    [
        ("mail", "mail-writes", "without your yes", "an email deleted"),
        ("drive", "drive-reach", "outside your folders", "a file deleted for good"),
    ],
)
def test_a_rule_for_mail_or_drive_that_doesnt_hold_fails(rules: str, check: str, holds: str, broken: str) -> None:
    host = safe_host()
    getattr(host, rules)[broken] = False
    code, results = run(host)
    found = results[check]
    assert (code, found["status"], broken in found["message"]) == (1, "failure", True)
    assert holds not in found["message"]
