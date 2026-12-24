from pathlib import Path

import pytest
from jess_host.doctor.facts import FactUnavailableError, PublishedPort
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
        },
        {"Name": "/jess-migrate-1", "Config": {"Env": None}, "NetworkSettings": {"Ports": {}}},
    ]
    api, migrate = parse_inspect(inspected)
    assert api.name == "jess-api-1"
    assert api.environment == {"PATH": "/usr/bin", "EMPTY": "", "WITH_EQUALS": "a=b"}
    assert api.ports == (PublishedPort("127.0.0.1", 8080, "8080/tcp"),)
    assert migrate.environment == {}
    assert migrate.ports == ()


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
