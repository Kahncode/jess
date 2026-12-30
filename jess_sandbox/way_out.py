"""
A run's one way to the network (tech §1.4): its requests, taken to the proxy with the run's token, which it never sees.

A run's network has nothing but its own loopback. `inside` listens there, before the program starts, and hands the
listening socket over: who calls it in the run is answered here, outside of it, and nothing else of a network is in
reach. The token goes in the head of each connection's first request alone. A tunnel has no other. Anything else is
asked to close after its answer, and a second request on it would have no token.
"""

import asyncio
import contextlib
import socket
from asyncio import StreamReader, StreamWriter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

# iron-proxy, on the network the sandbox shares with it alone (deploy/compose.yaml), and the second one, whose own way out
# is a computer at your home (tech §5.5). Jess names one for each run, which never knows which
PROXIES = {"direct": ("egress", 8080), "home": ("egress-home", 8080)}
_READ = 64 * 1024
_MOST_HEAD = 64 * 1024
_HEAD_SECONDS = 30
_REACHED_WITHIN_SECONDS = 10
# At once; the others wait
_MOST_CONNECTIONS = 64
_OURS = ("proxy-authorization", "proxy-connection", "connection")
_NO_ANSWER = b"HTTP/1.1 502 Bad Gateway\r\ncontent-length: 0\r\nconnection: close\r\n\r\n"


@asynccontextmanager
async def way_out(gate: socket.socket, token: str, proxy: tuple[str, int]) -> AsyncIterator[None]:
    """For as long as the block: then no connection of the run is left, whoever holds it."""
    room, connections = asyncio.Semaphore(_MOST_CONNECTIONS), set[asyncio.Task[None]]()

    async def answer(reader: StreamReader, writer: StreamWriter) -> None:
        task = asyncio.current_task()
        assert task is not None  # noqa: S101 - a connection has one
        connections.add(task)
        try:
            async with room:
                await _pass_on(reader, writer, token, proxy)
        except OSError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError:
            pass
        finally:
            connections.discard(task)
            writer.transport.abort()

    async def listen() -> None:
        if (listener := await _handed_over(gate)) is not None:
            server = await asyncio.start_server(answer, sock=listener, limit=_MOST_HEAD)
            try:
                await server.serve_forever()
            finally:
                server.close()

    listening = asyncio.create_task(listen())
    try:
        yield
    finally:
        ending = [listening, *connections]
        for each in ending:
            each.cancel()
        await asyncio.gather(*ending, return_exceptions=True)


async def _handed_over(gate: socket.socket) -> socket.socket | None:
    """None: the run ended before, or gave something else."""
    loop, there = asyncio.get_running_loop(), asyncio.Event()
    loop.add_reader(gate, there.set)
    try:
        await there.wait()
    finally:
        loop.remove_reader(gate)
    _, files, _, _ = socket.recv_fds(gate, 1, 1)
    if not files:
        return None
    listener = socket.socket(fileno=files[0])
    if listener.family != socket.AF_INET or not listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN):
        listener.close()
        return None
    listener.setblocking(False)  # noqa: FBT003 - its only argument
    return listener


async def _pass_on(reader: StreamReader, writer: StreamWriter, token: str, proxy: tuple[str, int]) -> None:
    async with asyncio.timeout(_HEAD_SECONDS):
        head = await reader.readuntil(b"\r\n\r\n")
    try:
        async with asyncio.timeout(_REACHED_WITHIN_SECONDS):
            from_proxy, to_proxy = await asyncio.open_connection(*proxy, limit=_READ)
    except OSError, TimeoutError:
        writer.write(_NO_ANSWER)
        await writer.drain()
        writer.write_eof()
        return
    try:
        to_proxy.write(with_token(head, token))
        async with asyncio.TaskGroup() as both:
            both.create_task(_pump(reader, to_proxy))
            both.create_task(_pump(from_proxy, writer))
    except ExceptionGroup:
        # One side is gone, and so is what the other had to say
        pass
    finally:
        to_proxy.transport.abort()


def with_token(head: bytes, token: str) -> bytes:
    """The request's head with the run's token in the place of whatever the program said of a proxy."""
    first, *lines = head.removesuffix(b"\r\n\r\n").split(b"\r\n")
    kept = [line for line in lines if line.split(b":")[0].strip().lower().decode("latin-1") not in _OURS]
    ours = [f"Proxy-Authorization: Bearer {token}".encode()]
    if not first.startswith(b"CONNECT "):
        ours.append(b"Connection: close")
    return b"\r\n".join([first, *ours, *kept]) + b"\r\n\r\n"


async def _pump(reader: StreamReader, writer: StreamWriter) -> None:
    while part := await reader.read(_READ):
        writer.write(part)
        await writer.drain()
    with contextlib.suppress(OSError):
        writer.write_eof()
