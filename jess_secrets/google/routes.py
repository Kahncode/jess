"""The service's routes for signing in: none answers with a token, a code or a client secret."""

from uuid import UUID

from fastapi import FastAPI, status

from jess_secrets.fields import Fields, NewClient
from jess_secrets.google.access import AccessTokens
from jess_secrets.google.send_probe import probe_sending
from jess_secrets.google.sign_ins import SignIns, check_connection
from jess_secrets.vault import Vault
from shared.mail_contract import SendProbe
from shared.secrets_contract import Connection, OpenedField
from shared.sign_in_contract import FinishSignIn, OpenClient, SignedInAccount, StartedSignIn, StartSignIn


def add_send_probe(app: FastAPI, vault: Vault, tokens: AccessTokens) -> None:
    @app.post("/accounts/send-probe")
    async def send_probe(user: UUID, connection: Connection) -> SendProbe:
        """Whether the account's token could send mail. Nothing is sent."""
        return await probe_sending(vault, tokens, user=user, connection=connection)


def add_sign_ins(app: FastAPI, sign_ins: SignIns, fields: Fields) -> None:
    @app.post("/clients/fields", status_code=status.HTTP_201_CREATED)
    async def open_client(body: OpenClient) -> OpenedField:
        check_connection(body.account.connection)
        return fields.open(NewClient(body.account, body.id))

    @app.post("/sign-ins", status_code=status.HTTP_201_CREATED)
    async def start(body: StartSignIn) -> StartedSignIn:
        return await sign_ins.start(body)

    @app.post("/sign-ins/finish")
    async def finish(body: FinishSignIn) -> SignedInAccount:
        return await sign_ins.finish(body)

    @app.delete("/accounts", status_code=status.HTTP_204_NO_CONTENT)
    def forget(user: UUID, connection: Connection) -> None:
        """The account was removed: nothing of it stays in the vault, nor in memory."""
        check_connection(connection)
        fields.forget(connection)
        sign_ins.forget(user, connection)

    @app.get("/accounts")
    def account(user: UUID, connection: Connection) -> SignedInAccount:
        """Which account a connection is signed in to, as the vault holds it."""
        return sign_ins.account(user, connection)
