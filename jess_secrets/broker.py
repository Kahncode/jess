"""
The broker (tech §1.5): sends a request for a connection, with its secret, and gives back the answer.

It refuses a secret of another connection, and any address that isn't HTTPS at one of the secret's allowed hosts, before
the secret goes anywhere. Redirects aren't followed: the answer says where, and the next request is checked like any
other. A use is written down before the request leaves. The value is never in what comes back, even when the service
repeats it.

A Google connection's secret is its sign-in, which never leaves for a request: an access token made from it does
(`jess_secrets.google.access`), and only on a read its allowlist holds (`jess_secrets.google.allowlist`) or a write its
rules let through (`jess_secrets.google.writes`), and to Gmail
only what `jess_secrets.google.mail` lists, to Drive what `jess_secrets.google.drive` lets through. The Maps key goes as it is, on the requests listed for it alone
(`jess_secrets.google.maps`). A request for a run that was stopped, or whose lease expired, isn't sent (`jess_secrets.runs`),
nor an effect that neither your yes nor a rule of yours allows (`jess_secrets.effects`).
"""

from collections.abc import Awaitable, Iterator, Mapping
from contextlib import contextmanager
from http import HTTPStatus

import httpx2
from starlette.concurrency import run_in_threadpool

from jess_secrets.effects import AllowedEffects
from jess_secrets.errors import NoAnswerError, NotSentError, RefusedAddressError, RefusedHeaderError
from jess_secrets.google import allowlist, drive, mail, maps
from jess_secrets.google.access import AccessTokens, SignIn
from jess_secrets.google.jess_calendar import JessCalendars
from jess_secrets.google.writes import Ask, WriteRules, write_of
from jess_secrets.runs import RevokedRuns
from jess_secrets.streaming import MASK, StreamedAnswer
from jess_secrets.vault import Vault
from shared.addresses import https_address
from shared.calendar_contract import UseCalendar
from shared.core.logging import get_logger
from shared.drive_contract import KeepDrive
from shared.effect_contract import Grant, TrustRules
from shared.forward_contract import ForwardRequest, ForwardResponse, RevokeRun
from shared.models_contract import PLACE_HOSTS
from shared.sign_in_contract import Permission
from shared.stream_contract import StreamHead

MAX_RESPONSE_BYTES = 10 * 1024 * 1024
_TIMEOUT_SECONDS = 60
# No connection was made, so nothing left. After any other error, the service may have got the request
_NOT_SENT = (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)
# Set by the broker or its connection: `Host` could name another site behind the allowed one's address
_OWN_HEADERS = frozenset(
    {"host", "content-length", "transfer-encoding", "connection", "keep-alive", "te", "trailer", "upgrade", "expect"}
)
# They describe the body as it was sent, before it was decoded
_STALE_HEADERS = frozenset({"content-encoding", "content-length", "transfer-encoding", "connection"})


def new_client(mounts: Mapping[str, httpx2.AsyncBaseTransport] | None = None) -> httpx2.AsyncClient:
    """`mounts`: hosts another address answers for, in the end-to-end tests' stack (`jess_secrets.elsewhere`)."""
    # No proxy or other setting from the environment, and no redirect: either would take the secret elsewhere
    return httpx2.AsyncClient(follow_redirects=False, trust_env=False, timeout=_TIMEOUT_SECONDS, mounts=mounts)


class Broker:
    def __init__(self, vault: Vault, client: httpx2.AsyncClient, tokens: AccessTokens) -> None:
        self._vault = vault
        self._client = client
        self._tokens = tokens
        self._runs = RevokedRuns(vault.path)
        self._effects = AllowedEffects(vault.path)
        self._writes = WriteRules(JessCalendars(vault.path))
        self._drive = drive.Drive.of(vault.path)

    async def forward(self, request: ForwardRequest) -> ForwardResponse:
        value, url, host = await self._secret_for(request)
        if maps.is_maps(request.connection):
            try:
                return await self._send(maps.checked(request, url), url, host, value)
            except RefusedAddressError:
                raise _refused(request, host) from None
        if not allowlist.is_google(request.connection):
            return await self._send(request, url, host, value)
        if mail.is_mail(url):
            return await self._mail(request, url, host, value)
        if drive.is_drive(url):
            return await self._in_drive(request, url, host, value)
        if not allowlist.allows(request.method, url, request.headers, request.body):
            try:
                return await self._write(request, url, host, value)
            except RefusedAddressError:
                raise _refused(request, host) from None
        _check_header(request)
        return await self._send_with_access(request, url, host, value)

    async def stream(self, request: ForwardRequest) -> StreamedAnswer:
        """
        Send it, and pass the answer on as it arrives: a model's reply.

        Not for Google's connections, whose requests have rules of their own: `forward` alone checks those.
        """
        value, url, host = await self._secret_for(request)
        if maps.is_maps(request.connection) or allowlist.is_google(request.connection):
            raise _refused(request, host)
        headers = await self._use(request, host, value)
        with no_answer(request.connection):
            sent = self._client.build_request(request.method, url, headers=headers, content=request.body)
            answer = await self._client.send(sent, stream=True)
        head = StreamHead(status=answer.status_code, headers=masked_headers(answer, value))
        return StreamedAnswer(answer, head, value, connection=request.connection, limit=MAX_RESPONSE_BYTES)

    async def _secret_for(self, request: ForwardRequest) -> tuple[str, httpx2.URL, str]:
        """The secret's value, with the address and host it may go to. Refused for any other connection or host."""
        secret = await run_in_threadpool(
            self._vault.use, request.secret_id, user=request.user, connection=request.connection
        )
        url, host = address_of(request.url)
        # A model place's key: its own host, whatever the key was saved with
        if host not in secret.allowed_hosts or host != PLACE_HOSTS.get(request.connection, host):
            raise _refused(request, host)
        if request.effect is not None:
            # Here, once for each request `jess` asks for: a grant is used up even if the service then never answers
            await run_in_threadpool(self._runs.check, request.run)
            await run_in_threadpool(self._effects.take, request, request.effect)
        return secret.value, url, host

    async def revoke(self, run: RevokeRun) -> None:
        await run_in_threadpool(self._runs.revoke, run)

    async def keep_grant(self, grant: Grant) -> None:
        await run_in_threadpool(self._effects.keep_grant, grant)

    async def keep_rules(self, rules: TrustRules) -> None:
        await run_in_threadpool(self._effects.keep_rules, rules)

    async def use_calendar(self, asked: UseCalendar) -> None:
        """You said that this is the Jess calendar: let Jess write there, if it could be."""
        if not allowlist.is_google(asked.connection):
            raise RefusedAddressError
        request = ForwardRequest(
            user=asked.user, connection=asked.connection, secret_id=asked.secret_id, method="GET", url=""
        )
        await self._writes.adopt(asked.calendar_id, asked.user, self._reader(request))

    async def _write(self, request: ForwardRequest, url: httpx2.URL, host: str, sign_in: str) -> ForwardResponse:
        write = write_of(request.method, url, request.headers, request.body, request.user)
        _check_header(request)
        stopped = await self._writes.stops(write, request.user, self._reader(request), request.effect)
        if stopped is not None:
            return stopped
        checked = request.model_copy(update={"headers": write.headers, "body": write.body})
        return await self._send_with_access(checked, url, host, sign_in)

    async def _mail(self, request: ForwardRequest, url: httpx2.URL, host: str, sign_in: str) -> ForwardResponse:
        try:
            asked = mail.mail_request(request.method, url, request.headers, request.body, request.effect)
            _check_header(request)
            _check_granted(asked.needs, sign_in)
            stopped = await mail.stops(asked, self._reader(request))
        except RefusedAddressError:
            raise _refused(request, host) from None
        if stopped is not None:
            return stopped
        checked = request.model_copy(update={"headers": asked.headers, "body": asked.body})
        return await self._send_with_access(checked, url, host, sign_in)

    async def keep_drive(self, asked: KeepDrive) -> None:
        """What you let Jess see in an account's Drive, from the next request on."""
        if not allowlist.is_google(asked.connection):
            raise RefusedAddressError
        await self._drive.keep(asked)

    async def _in_drive(self, request: ForwardRequest, url: httpx2.URL, host: str, sign_in: str) -> ForwardResponse:
        async def send(method: str, address: str, body: bytes, kind: str | None) -> ForwardResponse:
            given = {"method": method, "headers": {"Content-Type": kind} if kind else {}, "body": body}
            return await self._send_with_access(request.model_copy(update=given), httpx2.URL(address), host, sign_in)

        _check_header(request)
        try:
            return await self._drive.answer(request, url, send)
        except RefusedAddressError:
            raise _refused(request, host) from None

    def _reader(self, request: ForwardRequest) -> Ask:
        """Reads for the same connection, each checked like any other request."""

        def ask(address: str) -> Awaitable[ForwardResponse]:
            read = {"method": "GET", "url": address, "headers": {}, "body": b"", "effect": None}
            return self.forward(request.model_copy(update=read))

        return ask

    async def _send_with_access(
        self, request: ForwardRequest, url: httpx2.URL, host: str, sign_in: str
    ) -> ForwardResponse:
        """With an access token, and once more with a new one when the service refuses it before its time."""
        user, connection = request.user, request.connection
        token = await self._tokens.current(request.secret_id, sign_in, user=user, connection=connection)
        answer = await self._send(request, url, host, token)
        if answer.status != HTTPStatus.UNAUTHORIZED:
            return answer
        self._tokens.forget(request.secret_id, token)
        token = await self._tokens.current(request.secret_id, sign_in, user=user, connection=connection)
        return await self._send(request, url, host, token)

    async def _use(self, request: ForwardRequest, host: str, value: str) -> list[tuple[bytes, bytes]]:
        """Write the use down, and give the headers to send, with the secret."""
        headers = _headers(request.headers, request.secret_header)
        headers[request.secret_header] = f"{request.secret_prefix}{value}".encode()
        # At the last moment, for each request that leaves, the reads a write needs included
        await run_in_threadpool(self._runs.check, request.run)
        run = request.run.run if request.run else None
        await run_in_threadpool(
            self._vault.record_use, request.secret_id, connection=request.connection, run=run, host=host
        )
        return [(name.encode("ascii"), text) for name, text in headers.items()]

    async def _send(self, request: ForwardRequest, url: httpx2.URL, host: str, value: str) -> ForwardResponse:
        headers = await self._use(request, host, value)
        with no_answer(request.connection):
            async with self._client.stream(request.method, url, headers=headers, content=request.body) as response:
                body = await whole_body(response)
        content = body.replace(value.encode(), MASK.encode())
        return ForwardResponse.model_construct(
            status=response.status_code, headers=masked_headers(response, value), body=content
        )


@contextmanager
def no_answer(connection: str) -> Iterator[None]:
    try:
        yield
    except httpx2.HTTPError as error:
        # The error's name only: its words may quote a header, the secret's included
        get_logger().warning("No answer to a request", connection=connection, error=type(error).__name__)
        raise (NotSentError if isinstance(error, _NOT_SENT) else NoAnswerError) from None


def masked_headers(response: httpx2.Response, value: str | None) -> list[tuple[str, str]]:
    return [
        (name, text.replace(value, MASK) if value else text)
        for name, text in response.headers.multi_items()
        if name.lower() not in _STALE_HEADERS
    ]


def _refused(request: ForwardRequest, host: str) -> RefusedAddressError:
    get_logger().warning("Refused to send a secret", connection=request.connection, host=host, method=request.method)
    return RefusedAddressError()


def _check_header(request: ForwardRequest) -> None:
    if (request.secret_header.lower(), request.secret_prefix) != ("authorization", "Bearer "):
        raise RefusedHeaderError


def _check_granted(needs: Permission | None, sign_in: str) -> None:
    if needs is not None and needs not in SignIn.of(sign_in).granted:
        raise RefusedAddressError


def address_of(text: str) -> tuple[httpx2.URL, str]:
    """The address as it will be called, and its host as an allowed one is written."""
    try:
        return https_address(text)
    except ValueError:
        raise RefusedAddressError from None


def _headers(given: Mapping[str, str], secret_header: str) -> dict[str, bytes]:
    names = {name.lower() for name in given} | {secret_header.lower()}
    if names & _OWN_HEADERS or any(name.startswith("proxy-") for name in names):
        raise RefusedHeaderError
    if not all(name.isascii() for name in names):
        raise RefusedHeaderError
    return {name: value.encode() for name, value in given.items() if name.lower() != secret_header.lower()}


async def whole_body(response: httpx2.Response) -> bytes:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > MAX_RESPONSE_BYTES:
            raise NoAnswerError
    return bytes(body)
