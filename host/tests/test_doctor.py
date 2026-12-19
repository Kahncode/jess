"""`jess doctor --security` on a fake host: plain data, so the checks run without Docker and without the system."""

import io
import json
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest
from jess_host.doctor.facts import Container, Listener, PathInfo, PublishedPort
from jess_host.doctor.run import doctor

ROOT = Path("/srv/jess é")
UID, GID = 1001, 1002
SECRET = "s3cret-database-password"  # noqa: S105 - invented


@dataclass
class FakeHost:
    paths: dict[Path, PathInfo] = field(default_factory=dict)
    files: dict[Path, str] = field(default_factory=dict)
    sockets: list[Listener] = field(default_factory=list)
    running: list[Container] = field(default_factory=list)

    def path_info(self, path: Path) -> PathInfo | None:
        return self.paths.get(path)

    def read_text(self, path: Path) -> str | None:
        return self.files.get(path)

    def list_files(self, folder: Path) -> list[Path]:
        return sorted(path for path in self.files if path.parent == folder)

    def listeners(self) -> list[Listener]:
        return self.sockets

    def containers(self, project: str) -> list[Container]:  # noqa: ARG002
        return self.running


def safe_host() -> FakeHost:
    """A server set up as the shipped Compose file and the installer set it up."""
    folder = PathInfo(uid=UID, gid=GID, mode=0o42770, is_dir=True)
    return FakeHost(
        paths={ROOT / name: folder for name in ("data", "backups", "workspaces")},
        files={
            ROOT / "config" / ".env": f"JESS_ROOT={ROOT}\nJESS_UID={UID}\nJESS_GID={GID}\n",
            ROOT / "config" / "secrets" / "db_app_password": SECRET + "\n",
        },
        sockets=[Listener("127.0.0.1", 8080, "docker-proxy"), Listener("100.101.102.103", 443, "tailscaled")],
        running=[
            Container(
                "jess-api-1",
                {"PATH": "/app/.venv/bin:/usr/bin", "CONFIG_YAML_PATH": "/app/jess/config/config.prod.yaml"},
                (PublishedPort("127.0.0.1", 8080, "8080/tcp"), PublishedPort("127.0.0.1", 8081, "8081/tcp")),
            ),
            Container(
                "jess-postgres-1", {"PGDATA": "/var/lib/postgresql/18/docker", "POSTGRES_HOST_AUTH_METHOD": "trust"}
            ),
        ],
    )


def run(host: FakeHost) -> tuple[int, dict[str, dict[str, str]]]:
    out = io.StringIO()
    code = doctor(root=ROOT, project="jess", host=host, as_json=True, out=out)
    return code, {result["id"]: result for result in json.loads(out.getvalue())["results"]}


def statuses(results: dict[str, dict[str, str]]) -> dict[str, str]:
    return {result_id: result["status"] for result_id, result in results.items()}


def test_a_safe_server_passes() -> None:
    code, results = run(safe_host())
    assert code == 0
    assert set(statuses(results).values()) == {"pass"}


def test_a_jess_port_on_all_interfaces_fails() -> None:
    host = safe_host()
    api = host.running[0]
    host.running[0] = replace(api, ports=(PublishedPort("0.0.0.0", 8080, "8080/tcp"),))  # noqa: S104
    host.sockets.append(Listener("0.0.0.0", 8080, "docker-proxy"))  # noqa: S104
    code, results = run(host)
    assert code == 1
    assert results["listeners:jess:8080"]["status"] == "failure"
    assert "all interfaces" in results["listeners:jess:8080"]["message"]
    # The same socket isn't reported a second time as another program's
    assert "listeners:other:8080" not in results


@pytest.mark.parametrize("address", ["0.0.0.0", "::", "203.0.113.7"])  # noqa: S104
def test_another_program_listening_publicly_only_warns(address: str) -> None:
    host = safe_host()
    host.sockets.append(Listener(address, 22, "sshd"))
    code, results = run(host)
    assert code == 0
    assert results["listeners:other:22"]["status"] == "warning"


@pytest.mark.parametrize(
    ("info", "cause"),
    [
        (PathInfo(UID, GID, 0o40770, is_dir=True), "setgid"),
        (PathInfo(UID, GID, 0o42775, is_dir=True), "other users"),
        (PathInfo(UID, GID, 0o42750, is_dir=True), "group can't"),
        (PathInfo(0, GID, 0o42770, is_dir=True), "UID 0"),
        (PathInfo(UID, 0, 0o42770, is_dir=True), "GID 0"),
    ],
)
def test_a_shared_folder_with_the_wrong_owner_or_mode_fails(info: PathInfo, cause: str) -> None:
    host = safe_host()
    host.paths[ROOT / "data"] = info
    code, results = run(host)
    assert code == 1
    assert results["shared-folders:data"]["status"] == "failure"
    assert cause in results["shared-folders:data"]["message"]
    assert results["shared-folders:backups"]["status"] == "pass"


def test_a_missing_shared_folder_fails() -> None:
    host = safe_host()
    del host.paths[ROOT / "workspaces"]
    code, results = run(host)
    assert code == 1
    assert results["shared-folders:workspaces"]["status"] == "failure"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DATABASE__URL", f"postgresql://jess_app:{SECRET}@postgres/jess"),  # a known secret's value, under any name
        ("SOME_URL", "https://user:hunter22@example.com/"),  # a URL with a password
        ("UPDATER_TOKEN", "an-invented-token"),  # a name that says it's a secret
    ],
)
def test_a_secret_in_an_environment_variable_fails(name: str, value: str) -> None:
    host = safe_host()
    api = host.running[0]
    host.running[0] = replace(api, environment={**api.environment, name: value})
    code, results = run(host)
    assert code == 1
    result = results["environment-secrets:jess-api-1"]
    assert result["status"] == "failure"
    assert name in result["message"]
    assert value not in json.dumps(results)


def test_where_a_secret_is_mounted_is_not_a_secret() -> None:
    host = safe_host()
    host.running[0] = Container("jess-api-1", {"POSTGRES_PASSWORD_FILE": "/run/secrets/db_owner_password"})
    _, results = run(host)
    assert results["environment-secrets:jess-api-1"]["status"] == "pass"


def test_what_cant_be_read_fails_and_the_other_checks_still_run() -> None:
    host = safe_host()
    host.running.clear()  # Jess isn't running: its ports and environments can't be checked
    del host.files[ROOT / "config" / ".env"]
    code, results = run(host)
    assert code == 1
    assert statuses(results) == {
        "shared-folders": "failure",
        "listeners": "failure",
        "environment-secrets": "failure",
    }
