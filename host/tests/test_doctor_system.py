import re
import socket
from pathlib import Path

import pytest
from jess_host.doctor.facts import Confined, FactTimedOutError, FactUnavailableError, PublishedPort
from jess_host.doctor.system import SystemHost, parse_inspect, parse_proc_net

# Invented lines in the kernel's format: a header, then sl, local, remote, state… and the socket's inode (10th field)
TCP = """\
  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 00000000:0016 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 1111 1 0 100 0 0 10 0
   1: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 2222 1 0 100 0 0 10 0
   2: 0100007F:1F90 0100007F:C350 01 00000000:00000000 00:00000000 00000000     0        0 3333 1 0 100 0 0 10 0
"""
TCP6 = """\
  sl  local_address                         remote_address                        st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 00000000000000000000000000000000:0016 00000000000000000000000000000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 4444 1 0 100 0 0 10 0
   1: 00000000000000000000000001000000:0277 00000000000000000000000000000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 5555 1 0 100 0 0 10 0
"""


def test_listening_sockets_are_read_from_proc_net() -> None:
    assert parse_proc_net(TCP) == [("0.0.0.0", 22, "1111"), ("127.0.0.1", 8080, "2222")]  # noqa: S104
    assert parse_proc_net(TCP6) == [("::", 22, "4444"), ("::1", 631, "5555")]


def test_containers_are_read_from_docker_inspect() -> None:
    inspected = [
        {
            "Name": "/jess-api-1",
            "Config": {"Env": ["PATH=/usr/bin", "EMPTY=", "WITH_EQUALS=a=b"]},
            "NetworkSettings": {
                "Ports": {
                    "8080/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8080"}],
                    "9000/tcp": None,  # exposed, not published
                }
            },
            "Mounts": [
                {"Type": "bind", "Source": "/srv/jess é/data", "Destination": "/srv/jess/data"},
                {"Type": "volume", "Name": "jess_wal-g", "Source": "/var/lib/docker/volumes/jess_wal-g/_data"},
            ],
        },
        {"Name": "/jess-migrate-1", "Config": {"Env": None}, "NetworkSettings": {"Ports": {}}},
    ]
    api, migrate = parse_inspect(inspected)
    assert api.name == "jess-api-1"
    assert api.environment == {"PATH": "/usr/bin", "EMPTY": "", "WITH_EQUALS": "a=b"}
    assert api.ports == (PublishedPort("127.0.0.1", 8080, "8080/tcp"),)
    assert api.mounts == (Path("/srv/jess é/data"),)
    assert migrate.environment == {}
    assert migrate.ports == ()


@pytest.mark.parametrize(
    ("printed", "code", "found"),
    [
        ('{"through": ["a TCP socket"], "environment": ["LC_CTYPE"]}', 1, Confined(("a TCP socket",), ("LC_CTYPE",))),
        ("", 1, None),
    ],
)
def test_what_got_out_of_the_process_that_reads_files_is_read_though_it_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, printed: str, code: int, found: Confined | None
) -> None:
    docker = tmp_path / "docker"
    docker.write_text(f"#!/bin/sh\necho '{printed}'\nexit {code}\n", encoding="utf-8")
    docker.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    if found is None:
        with pytest.raises(FactUnavailableError):
            SystemHost().confined("jess-worker-1")
    else:
        assert SystemHost().confined("jess-worker-1") == found


def test_docker_or_the_api_too_slow_to_answer_is_told_from_one_that_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docker = tmp_path / "docker"
    docker.write_text("#!/bin/sh\nexec /bin/sleep 30\n", encoding="utf-8")
    docker.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr("jess_host.doctor.system._PROBE_TIMEOUT_SECONDS", 0.1)
    monkeypatch.setattr("jess_host.doctor.system._HTTP_TIMEOUT_SECONDS", 0.1)
    with pytest.raises(FactTimedOutError):
        SystemHost().sandbox_rules("jess-api-1")
    with socket.create_server(("127.0.0.1", 0)) as silent, pytest.raises(FactTimedOutError):
        SystemHost().http_status("GET", f"http://127.0.0.1:{silent.getsockname()[1]}/", {}, None)


def test_a_symlink_is_told_from_the_file_it_points_to(tmp_path: Path) -> None:
    key, link = tmp_path / "the é.key", tmp_path / "link é.key"
    key.write_text("invented", encoding="utf-8")
    link.symlink_to(key)
    found = [SystemHost().path_info(path) for path in (key, link)]
    assert [info.is_link for info in found if info] == [False, True]


def test_a_file_that_isnt_text_is_a_fact_unavailable(tmp_path: Path) -> None:
    key = tmp_path / "the é.key"
    key.write_bytes(b"\xff\xfe")
    with pytest.raises(FactUnavailableError):
        SystemHost().read_text(key)


def test_a_pattern_is_found_in_the_texts_of_a_folder_across_blocks_but_not_in_a_picture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("jess_host.doctor.system._BLOCK", 16)
    folder = tmp_path / "data é"
    (folder / "deep er").mkdir(parents=True)
    split, picture = folder / "deep er" / "notes.md", folder / "picture.png"
    split.write_bytes(b"." * 12 + b"the-token" + b"." * 40)
    picture.write_bytes(b"\x89PNG\0 the-token")
    (folder / "clean.txt").write_text("nothing", encoding="utf-8")
    pattern = re.compile(rb"the-token")

    assert SystemHost().texts_with(folder, pattern) == [split]
    assert SystemHost().texts_with(split, pattern) == [split]
    assert SystemHost().texts_with(tmp_path / "gone", pattern) == []
