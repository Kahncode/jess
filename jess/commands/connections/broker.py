"""An account's requests, through the broker of `secrets`, which holds its token (tech §1.5)."""

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

import httpx2

from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import (
    NoAnswerError,
    SecretNotFoundError,
    SecretsUnavailableError,
    SignInFailedError,
    VaultCannotOpenError,
)
from jess.providers.calendars import CalendarProvider
from jess.providers.link import Answer
from jess.providers.problems import (
    ClientRefusedError,
    NotSignedInError,
    ProviderError,
    RefusedByOrganizationError,
    SignInEndedError,
    UnreachableError,
)
from jess.providers.registry import calendars_of
from shared.secrets_contract import ForwardRequest, ForwardResponse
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
    # The sign-in's secret
    secret_id: UUID

    async def get(self, address: str, parameters: Mapping[str, str]) -> Answer:
        request = ForwardRequest(
            user=self.user,
            connection=self.connection,
            secret_id=self.secret_id,
            method="GET",
            url=str(httpx2.URL(address, params=dict(parameters))),
        )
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
    link = BrokerLink(client, account.user, account.connection, account.secret_id)
    return calendars_of(Provider(account.connection.partition(":")[0]), link, account.project)
