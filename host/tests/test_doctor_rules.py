"""The self-check of the rules `secrets` holds: the broker's for calendars and mailboxes, and those of notifications."""

from dataclasses import replace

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


def test_a_rule_for_mail_that_doesnt_hold_fails() -> None:
    host = safe_host()
    host.mail |= {"an email deleted": False}
    code, results = run(host)
    found = results["mail-writes"]
    assert (code, found["status"], "an email deleted" in found["message"]) == (1, "failure", True)
    assert "without your yes" not in found["message"]
