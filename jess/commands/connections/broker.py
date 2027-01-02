"""An account's requests, through the broker of `secrets`, which holds its token (tech §1.5)."""

import base64
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

import httpx2

from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import (
    AddressNotAllowedError,
    NoAnswerError,
    SecretNotFoundError,
    SecretsUnavailableError,
    SignInFailedError,
    VaultCannotOpenError,
)
from jess.providers.auto_reply import AutoReplyProvider
from jess.providers.calendars import CalendarProvider
from jess.providers.contacts import ContactsProvider
from jess.providers.files import FilesProvider
from jess.providers.link import Answer
from jess.providers.mail import MailProvider
from jess.providers.problems import (
    ClientRefusedError,
    NotSignedInError,
    ProviderError,
    RefusedByOrganizationError,
    SignInEndedError,
    UnreachableError,
)
from jess.providers.project_files import ProjectFilesProvider
from jess.providers.registry import auto_reply_of, calendars_of, contacts_of, files_of, mail_of, project_files_of
from jess.providers.writing import WriteRefusedError
from shared.forward_contract import ForwardRequest, ForwardResponse
from shared.mail_contract import MailLabel
from shared.sign_in_contract import Provider, SignedInAccount, SignInRefusal

_REFUSED: dict[SignInRefusal, type[ProviderError]] = {
    SignInRefusal.CLIENT_REFUSED: ClientRefusedError,
    SignInRefusal.ORGANIZATION: RefusedByOrganizationError,
}


@dataclass(frozen=True)
class BrokerLink:
    client: SecretsClient
    user: UUID
    connection: str
    # The sign-in's secret, or a key's
    secret_id: UUID
    # The header a key goes in, as it is; None for a sign-in, whose access token goes where they all do
    key_header: str | None = None

    async def get(self, address: str, parameters: Mapping[str, str]) -> Answer:
        try:
            return await self._forward("GET", address, parameters)
        except AddressNotAllowedError:
            raise UnreachableError from None

    async def send(
        self,
        method: Literal["POST", "PUT", "PATCH", "DELETE"],
        address: str,
        parameters: Mapping[str, str],
        body: Mapping[str, Any] | None,
        *,
        etag: str | None = None,
    ) -> Answer:
        headers = {"If-Match": etag} if etag else {}
        content = b"" if body is None else json.dumps(body).encode()
        try:
            return await self._forward(method, address, parameters, headers, content)
        except AddressNotAllowedError:
            raise WriteRefusedError from None

    async def _forward(
        self,
        method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"],
        address: str,
        parameters: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        content: bytes = b"",
    ) -> Answer:
        request = ForwardRequest(
            user=self.user,
            connection=self.connection,
            secret_id=self.secret_id,
            method=method,
            url=str(httpx2.URL(address, params=dict(parameters))),
            headers=dict(headers or {}),
            # Encoded: the contract's type decodes it
            body=base64.b64encode(content),
        )
        if self.key_header is not None:
            request = request.model_copy(update={"secret_header": self.key_header, "secret_prefix": ""})
        try:
            answer = await self.client.forward(request)
        except NoAnswerError, SecretsUnavailableError, VaultCannotOpenError:
            raise UnreachableError from None
        except SecretNotFoundError:
            raise NotSignedInError from None
        except SignInFailedError as error:
            # Whatever else it refused the refresh for, signing in again is the way out
            raise _REFUSED.get(error.refusal, SignInEndedError) from None
        return Answer(answer.status, answer.body, _retry_after(answer))


def _retry_after(answer: ForwardResponse) -> int | None:
    """In seconds, the form Google uses. A date, the other one HTTP allows, is left to the usual wait."""
    value = next((value for name, value in answer.headers if name.lower() == "retry-after"), "")
    return int(value) if value.isascii() and value.isdigit() else None


def calendars_through(client: SecretsClient, account: SignedInAccount) -> CalendarProvider:
    return calendars_of(_provider(account), _link(client, account), account.project)


def contacts_through(client: SecretsClient, account: SignedInAccount) -> ContactsProvider:
    return contacts_of(_provider(account), _link(client, account), account.project)


def files_through(client: SecretsClient, account: SignedInAccount) -> FilesProvider:
    return files_of(_provider(account), _link(client, account), account.project)


def project_files_through(client: SecretsClient, account: SignedInAccount) -> ProjectFilesProvider:
    return project_files_of(_provider(account), _link(client, account), account.project)


def mail_through(
    client: SecretsClient, account: SignedInAccount, labels: Mapping[MailLabel, str] | None = None
) -> MailProvider:
    """`labels`: the id of each of Jess's labels, to say which an email has."""
    return mail_of(_provider(account), _link(client, account), account.project, labels or {})


def auto_reply_through(client: SecretsClient, account: SignedInAccount) -> AutoReplyProvider:
    return auto_reply_of(_provider(account), _link(client, account), account.project)


def _provider(account: SignedInAccount) -> Provider:
    return Provider(account.connection.partition(":")[0])


def _link(client: SecretsClient, account: SignedInAccount) -> BrokerLink:
    return BrokerLink(client, account.user, account.connection, account.secret_id)
