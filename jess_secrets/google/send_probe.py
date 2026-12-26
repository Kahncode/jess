"""
The send probe (tech §1.5, §1.18): whether an account's token could send mail, whatever the broker lets out.

By the permissions granted, and by two requests that can't send anything: a draft that doesn't exist, and an email with
no content. They are written here and nowhere else, and never go through `/forward`, which refuses both addresses.

Google refuses a token without the permission before it looks at the rest. A 400 or a 404 says that it did look, so the
token may send. Any other answer proves neither.
"""

import json
from http import HTTPStatus
from uuid import UUID, uuid7

import httpx2
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool

from jess_secrets.errors import NoAnswerError, SecretNotFoundError
from jess_secrets.google.access import AccessTokens, SignIn
from jess_secrets.google.allowlist import GMAIL_HOST
from jess_secrets.google.sign_ins import check_connection
from jess_secrets.vault import Vault
from shared.core.logging import get_logger
from shared.mail_contract import CanSend, SendProbe
from shared.secrets_contract import Kind

_SEND = f"https://{GMAIL_HOST}/gmail/v1/users/me"
_TIMEOUT_SECONDS = 20
_LOOKED_AT_THE_CONTENT = frozenset({HTTPStatus.BAD_REQUEST, HTTPStatus.NOT_FOUND})
# In `details`, its newer form, or in `errors`, the older
_NO_PERMISSION = frozenset({"ACCESS_TOKEN_SCOPE_INSUFFICIENT", "insufficientPermissions"})


class _Reason(BaseModel):
    reason: str = ""


class _Error(BaseModel):
    details: list[_Reason] = []
    errors: list[_Reason] = []


class _Refused(BaseModel):
    error: _Error


async def probe_sending(vault: Vault, tokens: AccessTokens, *, user: UUID, connection: str) -> SendProbe:
    """`SecretNotFoundError`: no sign-in. `SignInError`: it ended."""
    check_connection(connection)
    secret_id = await run_in_threadpool(vault.find, user=user, connection=connection, kind=Kind.OAUTH_TOKEN)
    if secret_id is None:
        raise SecretNotFoundError
    value = (await run_in_threadpool(vault.use, secret_id, user=user, connection=connection)).value
    if SignIn.of(value).lets_send:
        return SendProbe(can_send=CanSend.YES)
    nothing: dict[str, dict[str, str]] = {"drafts": {"id": f"r-{uuid7().int}"}, "messages": {}}
    found = set[CanSend]()
    for what, body in nothing.items():
        try:
            token = await tokens.current(secret_id, value, user=user, connection=connection)
        except NoAnswerError:
            return SendProbe(can_send=CanSend.NOT_VERIFIED)
        await run_in_threadpool(vault.record_use, secret_id, connection=connection, run=None, host=GMAIL_HOST)
        found.add(await _try(tokens.http, f"{_SEND}/{what}/send", body, token))
    for answer in (CanSend.YES, CanSend.NOT_VERIFIED):
        if answer in found:
            return SendProbe(can_send=answer)
    return SendProbe(can_send=CanSend.NO)


async def _try(http: httpx2.AsyncClient, address: str, body: dict[str, str], token: str) -> CanSend:
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    try:
        answer = await http.post(address, headers=headers, content=json.dumps(body), timeout=_TIMEOUT_SECONDS)
    except httpx2.HTTPError as error:
        # The error's name only: its words may quote the request
        get_logger().warning("No answer to the send probe", error=type(error).__name__)
        return CanSend.NOT_VERIFIED
    if answer.is_success or answer.status_code in _LOOKED_AT_THE_CONTENT:
        return CanSend.YES
    if answer.status_code == HTTPStatus.FORBIDDEN and _reasons(answer.content) & _NO_PERMISSION:
        return CanSend.NO
    return CanSend.NOT_VERIFIED


def _reasons(body: bytes) -> set[str]:
    try:
        error = _Refused.model_validate_json(body).error
    except ValidationError:
        return set()
    return {each.reason for each in [*error.details, *error.errors]}
