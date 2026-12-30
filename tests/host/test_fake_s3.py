"""CI's `install` job waits for the fake bucket's line before Jess calls it, so the line must come once it listens."""

import socket
import ssl
import subprocess
import sys
from pathlib import Path

from tests.host.fake_s3 import certificate


def test_takes_connections_once_it_says_it_listens(tmp_path: Path) -> None:
    folder = tmp_path / "état s3"
    certificate(folder, "127.0.0.1")
    command = [sys.executable, "-m", "tests.host.fake_s3", "serve", str(folder), "127.0.0.1", "0"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as serving:  # noqa: S603 - this Python
        try:
            assert serving.stdout
            said, _, port = serving.stdout.readline().strip().rpartition(":")
            assert said == "Listening on 127.0.0.1"
            trusted = ssl.create_default_context(cafile=folder / "ca.crt")
            with (
                socket.create_connection(("127.0.0.1", int(port)), timeout=10) as connection,
                trusted.wrap_socket(connection, server_hostname="127.0.0.1") as secured,
            ):
                assert secured.version()
        finally:
            serving.kill()
