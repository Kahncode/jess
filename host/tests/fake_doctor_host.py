"""A fake host for the doctor: plain data, set up as a safe server until a test changes it."""

import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from jess_host.doctor.checks.access import PUBLIC_ROUTES
from jess_host.doctor.facts import (
    ApiRoute,
    Confined,
    Container,
    Listener,
    Network,
    PathInfo,
    PublishedPort,
    SendProbe,
)
from jess_host.doctor.run import doctor

ROOT = Path("/srv/jess é")
UID, GID = 1001, 1002
SECRET = "s3cret-database-password"  # noqa: S105 - invented
MASTER_KEY = "aW52ZW50ZWQtbWFzdGVyLWtleS1mb3ItdGVzdHMtMTI="
VAULT, KEY_FILE = ROOT / "vault", ROOT / "config" / "vault-key" / "master.key"
# As the release ships it
PROXY_CONFIG = Path(__file__).parents[2] / "deploy" / "egress" / "config.yaml"
ADDRESS = "https://jess.example.ts.net"
ROUTES = [
    *(ApiRoute(method, path, public=True) for method, path in sorted(PUBLIC_ROUTES)),
    ApiRoute("GET", "/api/spaces", public=False),
    ApiRoute("DELETE", "/api/spaces/{space_id}", public=False),
]


@dataclass
class FakeHost:
    paths: dict[Path, PathInfo] = field(default_factory=dict)
    files: dict[Path, str] = field(default_factory=dict)
    sockets: list[Listener] = field(default_factory=list)
    running: list[Container] = field(default_factory=list)
    routes: list[ApiRoute] = field(default_factory=list)
    # What each route answers without a session, by "METHOD URL": 401 unless set
    answers: dict[str, int] = field(default_factory=dict)
    asked: list[tuple[str, str, dict[str, str]]] = field(default_factory=list)
    networks: dict[str, Network] = field(default_factory=dict)
    logged: dict[str, str] = field(default_factory=dict)
    rules: dict[str, bool] = field(default_factory=lambda: {"inviting a guest": True, "emailing guests": True})
    settings: dict[str, str | None] = field(default_factory=lambda: {"seccomp": None, "apparmor": None})
    apart: dict[str, bool] = field(default_factory=lambda: {"a run can't read another's files": True})
    mail: dict[str, bool] = field(default_factory=lambda: {"an email without your yes": True})
    drive: dict[str, bool] = field(default_factory=lambda: {"a file outside your folders": True})
    parser: Confined = field(default_factory=lambda: Confined((), ("LC_CTYPE",)))
    ways_out: dict[str, bool] = field(default_factory=lambda: {"a stopped run is refused": True})
    pushes: dict[str, bool] = field(default_factory=lambda: {"a redirect isn't followed": True})
    home: dict[str, bool] = field(default_factory=lambda: {"Jess's own address in the tailnet doesn't answer": True})
    probes: list[SendProbe] = field(
        default_factory=lambda: [SendProbe("Google, work account", chosen=False, can_send="no")]
    )

    def path_info(self, path: Path) -> PathInfo | None:
        return self.paths.get(path)

    def read_text(self, path: Path) -> str | None:
        return self.files.get(path)

    def list_files(self, folder: Path) -> list[Path]:
        return sorted(path for path in self.files if path.parent == folder)

    def texts_with(self, path: Path, pattern: re.Pattern[bytes]) -> list[Path]:
        return sorted(
            each for each, text in self.files.items() if each.is_relative_to(path) and pattern.search(text.encode())
        )

    def listeners(self) -> list[Listener]:
        return self.sockets

    def containers(self, project: str) -> list[Container]:  # noqa: ARG002
        return self.running

    def network(self, name: str) -> Network:
        return self.networks[name]

    def logs(self, container: str) -> str:
        return self.logged.get(container, "")

    def api_routes(self, container: str) -> list[ApiRoute]:
        assert container == "jess-api-1"
        return self.routes

    def write_rules(self, container: str) -> dict[str, bool]:
        assert container == "jess-secrets-1"
        return self.rules

    def mail_rules(self, container: str) -> dict[str, bool]:
        assert container == "jess-secrets-1"
        return self.mail

    def drive_rules(self, container: str) -> dict[str, bool]:
        assert container == "jess-secrets-1"
        return self.drive

    def confined(self, container: str) -> Confined:
        assert container == "jess-worker-1"
        return self.parser

    def egress_rules(self, container: str) -> dict[str, bool]:
        assert container == "jess-secrets-1"
        return self.ways_out

    def push_rules(self, container: str) -> dict[str, bool]:
        assert container == "jess-secrets-1"
        return self.pushes

    def send_probes(self, container: str) -> list[SendProbe]:
        assert container == "jess-api-1"
        return self.probes

    def sandbox_settings(self, container: str) -> dict[str, str | None]:
        assert container == "jess-sandbox-1"
        return self.settings

    def sandbox_rules(self, container: str) -> dict[str, bool]:
        assert container == "jess-api-1"
        return self.apart

    def home_rules(self, container: str) -> dict[str, bool]:
        assert container == "jess-api-1"
        return self.home

    def http_status(self, method: str, url: str, headers: dict[str, str], body: bytes | None) -> int:  # noqa: ARG002
        self.asked.append((method, url, headers))
        return self.answers.get(f"{method} {url}", 401)


def safe_host() -> FakeHost:
    """A server set up as the shipped Compose file and the installer set it up."""
    folder = PathInfo(uid=UID, gid=GID, mode=0o42770, is_dir=True)
    return FakeHost(
        paths={
            **{ROOT / name: folder for name in ("data", "backups", "captures", "sources", "imports", "workspaces")},
            VAULT: PathInfo(UID, GID, 0o40700, is_dir=True),
            KEY_FILE: PathInfo(UID, GID, 0o100400, is_dir=False),
        },
        files={
            ROOT / "config" / ".env": f"JESS_ROOT={ROOT}\nJESS_UID={UID}\nJESS_GID={GID}\nJESS_ADDRESS={ADDRESS}\n",
            ROOT / "config" / "secrets" / "db_app_password": SECRET + "\n",
            KEY_FILE: MASTER_KEY + "\n",
            ROOT / "config" / "egress" / "config.yaml": PROXY_CONFIG.read_text(encoding="utf-8"),
        },
        sockets=[Listener("127.0.0.1", 8080, "docker-proxy"), Listener("100.101.102.103", 443, "tailscaled")],
        running=[
            Container(
                "jess-api-1",
                {"PATH": "/app/.venv/bin:/usr/bin", "CONFIG_YAML_PATH": "/app/jess/config/config.prod.yaml"},
                (PublishedPort("127.0.0.1", 8080, "8080/tcp"), PublishedPort("127.0.0.1", 8081, "8081/tcp")),
                (
                    ROOT / "data",
                    ROOT / "captures",
                    ROOT / "sources",
                    ROOT / "imports",
                    ROOT / "backups" / "db",
                    ROOT / "config" / "secrets" / "db_app_password",
                ),
            ),
            Container("jess-worker-1"),
            Container("jess-secrets-1", mounts=(VAULT, ROOT / "config" / "secrets" / "egress_token")),
            Container(
                "jess-egress-1",
                mounts=(
                    ROOT / "config" / "egress" / "config.yaml",
                    ROOT / "config" / "egress" / "start.sh",
                    ROOT / "config" / "egress-keys",
                    ROOT / "config" / "secrets" / "egress_token",
                ),
                networks=("jess_egress-internet", "jess_egress-secrets", "jess_sandbox"),
            ),
            Container(
                "jess-brain-1",
                mounts=(ROOT / "data", ROOT / "index", ROOT / "config" / "secrets" / "brain_token"),
                writable=(ROOT / "index",),
                networks=("jess_brain",),
            ),
            Container(
                "jess-sandbox-1",
                mounts=(ROOT / "config" / "secrets" / "sandbox_token", ROOT / "config" / "sandbox-ca"),
                networks=("jess_jess-sandbox", "jess_sandbox"),
            ),
            Container(
                "jess-postgres-1", {"PGDATA": "/var/lib/postgresql/18/docker", "POSTGRES_HOST_AUTH_METHOD": "trust"}
            ),
        ],
        networks={
            "jess_brain": Network(internal=True, containers=("jess-api-1", "jess-brain-1", "jess-worker-1")),
            "jess_jess-sandbox": Network(internal=True, containers=("jess-api-1", "jess-sandbox-1", "jess-worker-1")),
            "jess_sandbox": Network(internal=True, containers=("jess-egress-1", "jess-sandbox-1")),
            "jess_egress-secrets": Network(internal=True, containers=("jess-egress-1", "jess-secrets-1")),
            "jess_egress-internet": Network(internal=False, containers=("jess-egress-1",)),
        },
        routes=list(ROUTES),
    )


def run(host: FakeHost) -> tuple[int, dict[str, dict[str, str]]]:
    out = io.StringIO()
    code = doctor(root=ROOT, project="jess", host=host, as_json=True, out=out)
    return code, {result["id"]: result for result in json.loads(out.getvalue())["results"]}
