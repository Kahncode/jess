"""The Gmail adapter: the contract of every mail provider, on recorded answers, and whose words an email's text is."""

from collections.abc import Mapping
from typing import Any, override

import httpx2
import pytest

from jess.providers.google.mail import GoogleMail
from jess.providers.google.mail_text import split_html, split_quoted
from jess.providers.link import Answer
from jess.providers.mail import MailProvider
from jess.providers.problems import UnreachableError
from tests.fake_google import PROJECT, answer
from tests.fake_google.answers import RECORDINGS, recording
from tests.mail_contract import KNOWN, MailContract, MailSituation

_FAILURES = {
    MailSituation.PERMISSION_MISSING: "permission_missing",
    MailSituation.API_SWITCHED_OFF: "api_switched_off",
    MailSituation.SIGN_IN_ENDED: "sign_in_refused",
    MailSituation.RATE_LIMITED: "rate_limited",
    MailSituation.UNREACHABLE: "unavailable",
}


def _recorded() -> dict[tuple[str, httpx2.URL], str]:
    """Each recorded answer, by its request: what is asked must be what was recorded, its fields included."""
    names = [f"mail/{each.stem}" for each in (RECORDINGS / "mail").glob("*.json")]
    asked = {name: recording(name)["request"] for name in names}
    return {(each["method"], httpx2.URL(each["url"])): name for name, each in asked.items()}


class _Recorded:
    """A link that answers from the recordings."""

    def __init__(self, situation: MailSituation) -> None:
        self.situation = situation
        self.recorded = _recorded()

    async def get(self, address: str, parameters: Mapping[str, str]) -> Answer:
        if self.situation is MailSituation.UNREADABLE:
            return Answer(200, b"<html>Sign in to this network</html>")
        if failure := _FAILURES.get(self.situation):
            response = answer(failure)
        else:
            response = answer(self.recorded["GET", httpx2.URL(address, params=dict(parameters))])
        return Answer(response.status_code, response.content)

    async def send(
        self,
        method: str,
        address: str,
        parameters: Mapping[str, str],
        body: Mapping[str, Any] | None,
        *,
        etag: str | None = None,
    ) -> Answer:
        assert not parameters
        # A change names the version it is of, and `secrets` compares it
        assert (etag is not None) == (method in {"PUT", "DELETE"})
        if self.situation is MailSituation.DRAFT_CHANGED:
            return Answer(412, b"")
        if method == "DELETE":
            return Answer(204, b"")
        name = self.recorded[method, httpx2.URL(address)]
        if expected := recording(name)["request"].get("body"):
            assert body == expected
        response = answer(name)
        return Answer(response.status_code, response.content)


class TestGoogleMail(MailContract):
    @override
    def provider(self, situation: MailSituation) -> MailProvider:
        return GoogleMail(_Recorded(situation), PROJECT, KNOWN)


async def test_no_content_is_an_empty_answer_unless_a_field_is_needed() -> None:
    """Google's answer when it has none of the fields asked for."""

    class NoContent(_Recorded):
        @override
        async def get(self, address: str, parameters: Mapping[str, str]) -> Answer:
            return Answer(204, b"")

    mail = GoogleMail(NoContent(MailSituation.MAILBOX), PROJECT, KNOWN)

    assert await mail.search("from:nobody@example.com", 5) == ()
    with pytest.raises(UnreachableError):
        await mail.position()


@pytest.mark.parametrize(
    ("text", "yours"),
    [
        ("Nothing is quoted here: see you at 10:30.", "Nothing is quoted here: see you at 10:30."),
        ("Yes.\n\n> Shall we?", "Yes."),
        ("Yes.\n\nLe jeu. 24 déc. 2026 à 10:00, Marta Example <marta@example.com> a écrit :\nShall we?", "Yes."),
        ("Yes.\n\nOn Thu, 24 Dec 2026, Marta wrote:\n\n> Shall we?", "Yes."),
        ("Yes.\n\n-----Original Message-----\nFrom: Marta\nShall we?", "Yes."),
        ("Yes.\n\n________________________________\nShall we?", "Yes."),
        ("See below.\n\n*From:* Marta Example <marta@example.com>\n*Sent:* Thursday\nShall we?", "See below."),
        # An answer between the lines counts as quoted too, rather than the other way round
        ("Yes.\n> Shall we?\nYes, we shall.", "Yes."),
    ],
)
def test_what_an_email_you_sent_quotes_is_not_yours(text: str, yours: str) -> None:
    own, quoted = split_quoted(text)

    assert (own.strip(), own + quoted) == (yours, text)


@pytest.mark.parametrize(
    "quoted",
    [
        '<div class="gmail_quote"><div class="gmail_attr">Marta wrote</div>Shall we?</div>',
        "<blockquote type='cite'>Shall we?</blockquote>",
        '<div id="divRplyFwdMsg">Marta</div><div>Shall we?</div>',
        "<div>On Thursday, Marta &lt;marta@example.com&gt; wrote:</div><div>Shall we?</div>",
    ],
)
def test_nor_in_html(quoted: str) -> None:
    own, rest = split_html(f"<style>p {{}}</style><p>Yes,<br>gladly.</p>{quoted}<p>Sent from a phone</p>")

    assert own.split() == ["Yes,", "gladly."]
    assert "Shall we?" in rest
    assert "Sent from a phone" in rest
